"""V3-17 API and page tests. All rows are INVENTED synthetic data, never Olist records."""
import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.app.main import create_app

PROMISE_HEADER = ["customer_state", "target_on_time", "status", "recommended_promise_days",
                  "achieved_on_time_share", "current_mean_promise_days", "eligible_orders", "definition_version"]
SYNTHETIC_ROWS = [
    ["SP", "0.80", "ok", "8", "0.800000", "10.00", "250", "v1"],
    ["SP", "0.90", "ok", "9", "0.900000", "10.00", "250", "v1"],
    ["SP", "0.95", "ok", "10", "1.000000", "10.00", "250", "v1"],
    ["AC", "0.80", "insufficient_sample", "", "", "10.00", "10", "v1"],
    ["AC", "0.90", "insufficient_sample", "", "", "10.00", "10", "v1"],
    ["AC", "0.95", "insufficient_sample", "", "", "10.00", "10", "v1"],
]
PREDICT_BODY = {
    "purchase_timestamp": "2018-05-10T12:30:00",
    "estimated_delivery_date": "2018-06-01",
    "customer_state": "SP",
    "items": [{"price": 29.9, "freight_value": 10.2}],
}


def write_promise(path: Path, rows=SYNTHETIC_ROWS, header=PROMISE_HEADER) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


@pytest.fixture
def data_dir(tmp_path):
    write_promise(tmp_path / "promise_calibration.csv")
    return tmp_path


@pytest.fixture
def client(data_dir):
    return TestClient(create_app(data_directory=data_dir, template_directory=data_dir / "no-templates",
                                 static_directory=data_dir / "no-static"))


def fake_predictor(features):
    return {"prediction": "late", "probability_late": 0.4, "model_version": "synthetic-model-v0"}


def test_endpoint_returns_only_requested_target_with_caveat(client):
    response = client.get("/api/v1/analytics/promise-calibration", params={"target": "0.90"})
    assert response.status_code == 200
    body = response.json()
    assert body["definition_version"] == "v1"
    assert body["target_on_time"] == 0.9
    assert "not a model input" in body["caveat"]
    assert {row["target_on_time"] for row in body["series"]} == {0.9}
    sp = next(row for row in body["series"] if row["customer_state"] == "SP")
    assert sp["recommended_promise_days"] == 9
    assert sp["status"] == "ok"
    ac = next(row for row in body["series"] if row["customer_state"] == "AC")
    assert ac["status"] == "insufficient_sample"
    assert ac["recommended_promise_days"] is None


def test_default_target_is_090(client):
    body = client.get("/api/v1/analytics/promise-calibration").json()
    assert body["target_on_time"] == 0.9


@pytest.mark.parametrize("target", ["0.9", "0.85", "1.00", "abc", ""])
def test_invalid_target_is_422_invalid_input(client, target):
    response = client.get("/api/v1/analytics/promise-calibration", params={"target": target})
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"


def test_missing_file_is_503_data_unavailable(tmp_path):
    client = TestClient(create_app(data_directory=tmp_path, template_directory=tmp_path / "none",
                                   static_directory=tmp_path / "none-static"))
    response = client.get("/api/v1/analytics/promise-calibration", params={"target": "0.90"})
    assert response.status_code == 503
    assert response.json()["code"] == "DATA_UNAVAILABLE"


@pytest.mark.parametrize("rows,header", [
    (SYNTHETIC_ROWS, ["bad", "header"]),
    ([["SP", "0.90", "ok", "9", "0.500000", "10.00", "250", "v1"]], PROMISE_HEADER),   # share below target
    ([["SP", "0.90", "ok", "9", "0.900000", "10.00", "50", "v1"]], PROMISE_HEADER),   # ok below sample floor
    ([["SP", "0.90", "ok", "9", "0.900000", "10.00", "250", "v1"],
      ["SP", "0.90", "ok", "9", "0.900000", "10.00", "250", "v1"]], PROMISE_HEADER),  # duplicate key
    ([["XX", "0.90", "ok", "9", "0.900000", "10.00", "250", "v1"]], PROMISE_HEADER),  # not a UF
    ([["SP", "0.90", "unknown", "9", "0.900000", "10.00", "250", "v1"]], PROMISE_HEADER),
])
def test_invalid_file_is_500_data_invalid(tmp_path, rows, header):
    write_promise(tmp_path / "promise_calibration.csv", rows=rows, header=header)
    client = TestClient(create_app(data_directory=tmp_path, template_directory=tmp_path / "none",
                                   static_directory=tmp_path / "none-static"))
    response = client.get("/api/v1/analytics/promise-calibration", params={"target": "0.90"})
    assert response.status_code == 500
    assert response.json()["code"] == "DATA_INVALID"


def live_templates_client(data_dir):
    return TestClient(create_app(data_directory=data_dir, static_directory=data_dir / "no-static"))


def test_delivery_page_renders_calibrator_card_with_caveat(data_dir):
    response = live_templates_client(data_dir).get("/delivery")
    assert response.status_code == 200
    assert "Delivery Promise Calibrator" in response.text
    assert "not a model input" in response.text
    assert "Insufficient sample" in response.text
    assert "9 days" in response.text


def test_delivery_page_without_file_shows_empty_state_and_stays_available(tmp_path):
    response = live_templates_client(tmp_path).get("/delivery")
    assert response.status_code == 200
    assert "Promise calibration will appear here" in response.text


def test_delivery_page_with_invalid_file_hides_card_only(tmp_path):
    write_promise(tmp_path / "promise_calibration.csv", header=["bad", "header"])
    response = live_templates_client(tmp_path).get("/delivery")
    assert response.status_code == 200
    assert "failed validation" in response.text
    assert "Insufficient sample" not in response.text


def test_predict_response_is_unchanged_with_or_without_calibration_file(tmp_path):
    with_file = tmp_path / "with"
    without_file = tmp_path / "without"
    with_file.mkdir()
    without_file.mkdir()
    write_promise(with_file / "promise_calibration.csv")
    responses = []
    for directory in (with_file, without_file):
        client = TestClient(create_app(data_directory=directory, template_directory=directory / "none",
                                       static_directory=directory / "none-static", prediction_callable=fake_predictor))
        response = client.post("/api/v1/predict", json=PREDICT_BODY)
        assert response.status_code == 200
        responses.append(response.json())
    assert responses[0] == responses[1]
    assert "promise" not in str(responses[0]).lower()


def test_predict_rejects_promise_style_fields(client):
    body = {**PREDICT_BODY, "promise_days": 9}
    response = client.post("/api/v1/predict", json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"
