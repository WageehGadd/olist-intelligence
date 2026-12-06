"""V3-17 Delivery Promise Calibrator producer.

Retrospective planning aid only. It summarises historical purchase-to-delivery
days for the delay-KPI eligible population. Its output is never a model input,
never a prediction, and never a replacement for the Hamza KPI owner.
"""
from __future__ import annotations

import csv
import json
import math
import os
import tempfile
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ORDERS = ROOT / "data" / "processed" / "orders_clean.csv"
DEFAULT_KPIS = ROOT / "data" / "processed" / "sql_kpis.csv"
DEFAULT_OUTPUT = ROOT / "data" / "processed" / "promise_calibration.csv"

TARGETS = ("0.80", "0.90", "0.95")
MIN_ORDERS = 200
DEFINITION_VERSION = "v1"
HEADER = [
    "customer_state",
    "target_on_time",
    "status",
    "recommended_promise_days",
    "achieved_on_time_share",
    "current_mean_promise_days",
    "eligible_orders",
    "definition_version",
]
CAVEAT = (
    "Retrospective planning aid from historical delivered orders. It is not a model input, "
    "not a prediction, and does not show that promising more days would change customer behaviour."
)


def eligible_orders(orders_path: Path = DEFAULT_ORDERS) -> pd.DataFrame:
    """Delay-KPI eligible population: delivered, valid dates, no date before purchase."""
    raw = pd.read_csv(orders_path, dtype=str, keep_default_na=False)
    raw = raw[raw["order_status"] == "delivered"]
    work = pd.DataFrame({"customer_state": raw["customer_state"]})
    for column in ("purchase_date", "estimated_delivery_date", "delivered_date"):
        work[column] = pd.to_datetime(raw[column], format="%Y-%m-%d", errors="coerce")
    work = work.dropna(subset=["purchase_date", "estimated_delivery_date", "delivered_date"])
    work = work[
        (work["customer_state"] != "")
        & (work["estimated_delivery_date"] >= work["purchase_date"])
        & (work["delivered_date"] >= work["purchase_date"])
    ].copy()
    work["actual_days"] = (work["delivered_date"] - work["purchase_date"]).dt.days
    work["promised_days"] = (work["estimated_delivery_date"] - work["purchase_date"]).dt.days
    return work[["customer_state", "actual_days", "promised_days"]]


def kpi_denominator(kpi_path: Path = DEFAULT_KPIS) -> int:
    """Hamza's all-period delay-rate denominator, used only for reconciliation."""
    with Path(kpi_path).open("r", encoding="utf-8-sig", newline="") as stream:
        rows = [row for row in csv.DictReader(stream)
                if row["kpi_name"] == "delay_rate_calendar" and row["period"] == "all"]
    if len(rows) != 1:
        raise ValueError("sql_kpis.csv must contain exactly one all-period delay_rate_calendar row")
    return int(rows[0]["denominator_count"])


def calibration_rows(eligible: pd.DataFrame) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for state, group in sorted(eligible.groupby("customer_state")):
        count = len(group)
        mean_promise = f"{float(group['promised_days'].mean()):.2f}"
        cumulative = group["actual_days"].value_counts().sort_index().cumsum()
        for target in TARGETS:
            row = {
                "customer_state": state,
                "target_on_time": target,
                "current_mean_promise_days": mean_promise,
                "eligible_orders": str(count),
                "definition_version": DEFINITION_VERSION,
            }
            if count < MIN_ORDERS:
                rows.append({**row, "status": "insufficient_sample",
                             "recommended_promise_days": "", "achieved_on_time_share": ""})
                continue
            # Exact integer threshold: smallest day count covering at least target*n orders.
            needed = math.ceil(Decimal(target) * count)
            days = int(cumulative[cumulative >= needed].index[0])
            achieved = int(cumulative.loc[days]) / count
            if achieved < float(target):
                raise ValueError(f"Calibration failed to reach target {target} for {state}")
            rows.append({**row, "status": "ok", "recommended_promise_days": str(days),
                         "achieved_on_time_share": f"{achieved:.6f}"})
    return rows


def write_atomic(rows: list[dict[str, str]], output_path: Path = DEFAULT_OUTPUT) -> None:
    """Write to a temporary file in the target folder, fsync, then replace in one step."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=output_path.parent, prefix=".promise_calibration.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=HEADER, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, output_path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def build(orders_path: Path = DEFAULT_ORDERS, kpi_path: Path = DEFAULT_KPIS,
          output_path: Path = DEFAULT_OUTPUT) -> dict:
    eligible = eligible_orders(orders_path)
    total = len(eligible)
    expected = kpi_denominator(kpi_path)
    if total != expected:
        raise ValueError(f"Reconciliation failed: {total} eligible orders != {expected} delay-rate denominator")
    rows = calibration_rows(eligible)
    per_target = {target: sum(int(row["eligible_orders"]) for row in rows if row["target_on_time"] == target)
                  for target in TARGETS}
    if any(value != total for value in per_target.values()):
        raise ValueError("Per-state eligible counts do not sum to the population total")
    write_atomic(rows, output_path)
    return {"eligible_orders_total": total, "per_target_sum": per_target, "rows": len(rows),
            "output": str(output_path)}


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
