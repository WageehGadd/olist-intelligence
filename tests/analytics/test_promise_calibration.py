"""V3-17 producer tests. All rows are INVENTED synthetic data, never Olist records."""
import csv
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from src.analytics import promise_calibration as pc  # noqa: E402

ORDER_COLUMNS = ["order_id", "customer_id", "order_status", "purchase_ts", "estimated_delivery_ts",
                 "delivered_customer_ts", "purchase_date", "estimated_delivery_date", "delivered_date",
                 "customer_state", "row_quality_flags"]


def order(i, state, purchase="2018-01-01", estimate="2018-01-11", delivered="2018-01-05", status="delivered"):
    return {"order_id": f"synthetic-{i}", "customer_id": f"c-{i}", "order_status": status,
            "purchase_ts": f"{purchase} 10:00:00", "estimated_delivery_ts": estimate,
            "delivered_customer_ts": delivered, "purchase_date": purchase,
            "estimated_delivery_date": estimate, "delivered_date": delivered,
            "customer_state": state, "row_quality_flags": ""}


def synthetic_orders():
    """SP: 250 orders, actual days 1..10 (25 each), promise always 10 days -> exact thresholds 8 / 9 / 10.
    AC: 10 orders (insufficient sample).
    """
    rows = []
    for k in range(250):
        days = k % 10 + 1
        delivered = (pd.Timestamp("2018-01-01") + pd.Timedelta(days=days)).strftime("%Y-%m-%d")
        rows.append(order(f"sp-{k}", "SP", delivered=delivered, estimate="2018-01-11"))
    for k in range(10):
        rows.append(order(f"ac-{k}", "AC", delivered="2018-01-03", estimate="2018-01-11"))
    return rows


def write_orders(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=ORDER_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_kpis(path, denominator):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["kpi_name", "period", "value", "unit", "population", "numerator_count", "denominator_count", "definition_version"])
        writer.writerow(["delay_rate_calendar", "all", "0.1", "fraction", "eligible delivered orders", "1", str(denominator), "v1"])
    return path


def load_output(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def paths(tmp_path):
    orders = write_orders(tmp_path / "orders.csv", synthetic_orders())
    kpis = write_kpis(tmp_path / "kpis.csv", denominator=260)
    return orders, kpis, tmp_path / "out" / "promise_calibration.csv"


def test_exact_thresholds_for_synthetic_state(paths):
    orders, kpis, out = paths
    pc.build(orders, kpis, out)
    rows = {(r["customer_state"], r["target_on_time"]): r for r in load_output(out)}
    assert rows[("SP", "0.80")]["recommended_promise_days"] == "8"
    assert rows[("SP", "0.90")]["recommended_promise_days"] == "9"
    assert rows[("SP", "0.95")]["recommended_promise_days"] == "10"
    assert rows[("SP", "0.95")]["achieved_on_time_share"] == "1.000000"
    assert rows[("SP", "0.80")]["current_mean_promise_days"] == "10.00"


def test_small_state_is_guarded_as_insufficient_sample(paths):
    orders, kpis, out = paths
    pc.build(orders, kpis, out)
    for target in pc.TARGETS:
        row = next(r for r in load_output(out) if r["customer_state"] == "AC" and r["target_on_time"] == target)
        assert row["status"] == "insufficient_sample"
        assert row["recommended_promise_days"] == ""
        assert row["achieved_on_time_share"] == ""


def test_recommended_days_are_nondecreasing_with_target(paths):
    orders, kpis, out = paths
    pc.build(orders, kpis, out)
    sp = [int(r["recommended_promise_days"]) for r in load_output(out) if r["customer_state"] == "SP"]
    assert sp == sorted(sp)


def test_ineligible_rows_are_excluded_from_population(tmp_path):
    rows = synthetic_orders()
    rows.append(order("bad-status", "SP", status="shipped"))
    rows.append(order("no-delivery", "SP", delivered=""))
    rows.append(order("estimate-before-purchase", "SP", estimate="2017-12-31"))
    rows.append(order("delivered-before-purchase", "SP", delivered="2017-12-31"))
    orders = write_orders(tmp_path / "orders.csv", rows)
    eligible = pc.eligible_orders(orders)
    assert len(eligible) == 260


def test_reconciliation_mismatch_stops_and_writes_nothing(paths):
    orders, _, out = paths
    bad_kpis = write_kpis(out.parent.parent / "bad_kpis.csv", denominator=999)
    with pytest.raises(ValueError, match="Reconciliation failed"):
        pc.build(orders, bad_kpis, out)
    assert not out.exists()


def test_failed_publish_preserves_previous_output(paths, monkeypatch):
    orders, kpis, out = paths
    pc.build(orders, kpis, out)
    before = out.read_bytes()

    def explode(*args, **kwargs):
        raise OSError("simulated write failure")

    monkeypatch.setattr(pc.csv, "DictWriter", explode)
    with pytest.raises(OSError):
        pc.build(orders, kpis, out)
    assert out.read_bytes() == before
    assert not [p for p in out.parent.iterdir() if p.name.startswith(".promise_calibration.")]


def test_output_header_is_exact_and_no_temporary_files_left(paths):
    orders, kpis, out = paths
    pc.build(orders, kpis, out)
    with out.open(encoding="utf-8") as stream:
        assert next(csv.reader(stream)) == pc.HEADER
    assert not [p for p in out.parent.iterdir() if p.name.startswith(".promise_calibration.")]


def test_ml_and_predict_never_reference_promise_calibration():
    """Non-interference: the retrospective aid is not a model feature or a prediction input."""
    ml_files = list((REPO_ROOT / "src" / "ml").glob("*.py"))
    predict_files = [REPO_ROOT / "src" / "app" / "routes" / "prediction.py"]
    for path in ml_files + predict_files:
        text = path.read_text(encoding="utf-8")
        for token in ("promise_calibration", "promise-calibration", "PromiseCalibration", "analytics.promise"):
            assert token not in text, (path, token)
