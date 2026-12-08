"""V3-16 POST /api/v1/analyze-review and analyzer card. All text and artifacts are synthetic."""

import logging
import subprocess
import sys
from functools import partial
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.app.main import create_app
from src.ml import predict_nlp_reviews as inference

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1/analyze-review"
MARKER = "segredomarcador"
INVALID = {"detail": "Invalid review request", "code": "INVALID_INPUT"}
UNAVAILABLE = {"detail": "Model artifact is unavailable", "code": "MODEL_UNAVAILABLE"}
RESULT = {
    "sentiment": "negative",
    "confidence": 0.9,
    "is_delivery_complaint": True,
    "delay_complaint_prob": 0.8,
    "top_tokens": [{"token": "não", "attention": 0.6}, {"token": "chegou", "attention": 0.4}],
    "model_version": "synthetic-v0",
    "notice": inference.REVIEW_NOTICE,
}
PREDICTION_REQUEST = {
    "purchase_timestamp": "2018-01-02T10:00:00",
    "estimated_delivery_date": "2018-01-20",
    "customer_state": "SP",
    "items": [{"price": 10.0, "freight_value": 2.0}],
}


def client_for(analyzer=None, predictor=None):
    return TestClient(create_app(review_analyzer=analyzer, prediction_callable=predictor))


def test_valid_request_returns_exact_contract_and_trims_text():
    seen = []
    client = client_for(lambda text: seen.append(text) or dict(RESULT))

    response = client.post(URL, json={"review_text": "  não chegou  "})

    assert response.status_code == 200
    assert response.json() == RESULT
    assert seen == ["não chegou"]


def test_length_limit_applies_after_trimming():
    client = client_for(lambda text: dict(RESULT))

    assert client.post(URL, json={"review_text": "  " + "a" * 2000 + "  "}).status_code == 200
    assert client.post(URL, json={"review_text": "a" * 2001}).status_code == 422


@pytest.mark.parametrize("body", [
    {},
    {"review_text": ""},
    {"review_text": "   "},
    {"review_text": None},
    {"review_text": 7},
    {"review_text": [MARKER]},
    {"review_text": MARKER * 200},
    {"review_text": MARKER, "order_ref": "x"},
    {"text": MARKER},
    [MARKER],
])
def test_invalid_requests_are_422_without_echo(body):
    client = client_for(lambda text: pytest.fail("analyzer must not run"))

    response = client.post(URL, json=body)

    assert response.status_code == 422
    assert response.json() == INVALID


def test_malformed_json_is_422_without_echo():
    client = client_for(lambda text: pytest.fail("analyzer must not run"))

    response = client.post(URL, content=f"{{{MARKER}", headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert MARKER not in response.text


def test_text_with_no_words_is_422(tmp_path):
    client = client_for(partial(inference.analyze_review, artifacts_dir=tmp_path))

    response = client.post(URL, json={"review_text": "..."})

    assert response.status_code == 422
    assert response.json() == INVALID


@pytest.mark.parametrize("present", [[], ["model.pt"], ["model.pt", "vocab.json", "metadata.json"]])
def test_missing_or_invalid_artifacts_are_503_without_a_score(tmp_path, present):
    for name in present:
        (tmp_path / name).write_text("{}", encoding="utf-8")
    client = client_for(partial(inference.analyze_review, artifacts_dir=tmp_path))

    response = client.post(URL, json={"review_text": "não chegou"})

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


def test_default_analyzer_reports_unavailable_when_artifacts_are_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(inference, "ARTIFACTS_DIR", tmp_path)

    response = client_for().post(URL, json={"review_text": "não chegou"})

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


def test_app_starts_and_serves_other_routes_without_torch():
    script = (
        "import sys; sys.modules['torch'] = None\n"
        "from fastapi.testclient import TestClient\n"
        "from src.app.main import app\n"
        "client = TestClient(app)\n"
        "assert client.get('/health').status_code == 200\n"
        "assert client.get('/predict').status_code == 200\n"
        f"response = client.post('{URL}', json={{'review_text': 'bom'}})\n"
        "assert response.status_code == 503 and response.json()['code'] == 'MODEL_UNAVAILABLE'\n"
    )

    completed = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True)

    assert completed.returncode == 0, completed.stderr


def test_review_text_is_not_logged(tmp_path, caplog):
    client = client_for(partial(inference.analyze_review, artifacts_dir=tmp_path))

    with caplog.at_level(logging.DEBUG):
        client.post(URL, json={"review_text": MARKER})
        client_for(lambda text: dict(RESULT)).post(URL, json={"review_text": MARKER})

    assert MARKER not in caplog.text


def test_end_to_end_with_synthetic_artifacts(tmp_path):
    torch = pytest.importorskip("torch")
    from src.ml.nlp_model import ReviewClassifier
    from src.ml.train_nlp_reviews import save_artifacts

    vocabulary = {"<PAD>": 0, "<UNK>": 1, "não": 2, "chegou": 3}
    metrics = {
        "macro_f1": 0.5, "roc_auc": 0.5,
        "sentiment_confusion_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "complaint_confusion_matrix": [[1, 0], [0, 1]],
    }
    torch.manual_seed(0)
    model = ReviewClassifier(vocab_size=4, embedding_dim=8, hidden_dim=4)
    save_artifacts(tmp_path, model.state_dict(), vocabulary, {
        "label_definitions": {"sentiment": "synthetic", "delivery_complaint": "synthetic"},
        "config": {"vocab_size": 4, "embedding_dim": 8, "hidden_dim": 4,
                   "num_sentiment_classes": 3, "max_sequence_length": 6},
        "sentiment_labels": {"negative": 0, "neutral": 1, "positive": 2},
        "complaint_threshold": 0.5,
        "metrics": {"validation": metrics, "test": metrics},
    })
    client = client_for(partial(inference.analyze_review, artifacts_dir=tmp_path))

    response = client.post(URL, json={"review_text": "Não chegou"})

    assert response.status_code == 200
    assert set(response.json()) == set(RESULT)
    assert {item["token"] for item in response.json()["top_tokens"]} == {"não", "chegou"}


def test_predict_page_renders_the_analyzer_card():
    response = client_for().get("/predict")

    assert response.status_code == 200
    assert "Review Sentiment &amp; Delay Complaint Analyzer" in response.text
    assert 'id="review-form"' in response.text
    textarea = response.text.split('<textarea', 1)[1].split(">", 1)[0]
    assert 'id="review-text"' in textarea and 'maxlength="2000"' in textarea
    assert "name=" not in textarea  # the text can never join a plain form submission
    script = (ROOT / "static" / "js" / "predict.js").read_text(encoding="utf-8")
    assert f'ANALYZE_REVIEW_URL = "{URL}"' in script


def test_delivery_prediction_is_unaffected_by_the_review_analyzer():
    rows = []

    def predictor(row):
        rows.append(dict(row))
        return {"prediction": "on_time", "probability_late": 0.1, "model_version": "synthetic"}

    client = client_for(lambda text: dict(RESULT), predictor)
    before = client.post("/api/v1/predict", json=PREDICTION_REQUEST)
    client.post(URL, json={"review_text": "não chegou"})
    after = client.post("/api/v1/predict", json=PREDICTION_REQUEST)

    assert before.status_code == after.status_code == 200
    assert before.json() == after.json()
    assert rows[0] == rows[1]
    for field in ("review_text", "sentiment", "delay_complaint_prob"):
        extra = client.post("/api/v1/predict", json={**PREDICTION_REQUEST, field: "x"})
        assert extra.status_code == 422
