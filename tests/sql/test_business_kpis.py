"""Contract and reconciliation tests for V3-03 using synthetic SQLite rows."""
from __future__ import annotations

import csv
import os
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.sql.business_kpis import CATEGORY_HEADER, KPI_HEADER, generate_kpis

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "src" / "sql" / "schema.sql"


def create_database(path: Path, *, empty: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        if empty:
            return
        conn.executemany(
            "INSERT INTO customers (customer_id, customer_unique_id, customer_state) VALUES (?, ?, ?)",
            [
                ("c1", "u1", "SP"), ("c2", "u1", "RJ"),
                ("c3", "u3", "SP"), ("c4", "u4", "MG"),
                ("c5", "u5", "SP"), ("c6", "u6", "PR"),
            ],
        )
        conn.execute(
            "INSERT INTO sellers (seller_id, seller_state) VALUES ('s1', 'SP')"
        )
        conn.executemany(
            "INSERT INTO product_category_name_translation VALUES (?, ?)",
            [("casa", "home")],
        )
        conn.executemany(
            "INSERT INTO products (product_id, product_category_name) VALUES (?, ?)",
            [("p1", "casa"), ("p2", None), ("p3", "untranslated")],
        )
        conn.executemany(
            """INSERT INTO orders (
                   order_id, customer_id, order_status, order_purchase_timestamp,
                   order_estimated_delivery_date, order_delivered_customer_date
               ) VALUES (?, ?, ?, ?, ?, ?)""",
            [
                ("o1", "c1", "delivered", "2024-01-10 10:00:00", "2024-01-11", "2024-01-11 23:59:59"),
                ("o2", "c2", "delivered", "2024-01-31 23:59:00", "2024-02-01", "2024-02-02 00:01:00"),
                ("o3", "c3", "delivered", "2024-02-01 10:00:00", "2024-01-31", "2024-02-02 10:00:00"),
                ("o4", "c4", "delivered", "2024-02-02 10:00:00", "2024-02-03", "2024-02-01 23:00:00"),
                ("o5", "c5", "delivered", "2024-02-03 10:00:00", "2024-02-04", "2024-02-04 20:00:00"),
                ("o6", "c6", "canceled", "2024-01-15 10:00:00", "2024-01-20", None),
                ("o7", "c5", "delivered", "2024-03-03 10:00:00", "not-a-date", "2024-03-04 10:00:00"),
            ],
        )
        conn.executemany(
            """INSERT INTO order_items
               (order_id, order_item_id, product_id, seller_id, price, freight_value)
               VALUES (?, ?, ?, 's1', ?, ?)""",
            [
                ("o1", 1, "p1", 100.0, 10.0),
                ("o1", 2, "p2", 25.0, 5.0),
                ("o2", 1, "p3", 50.0, 10.0),
                ("o5", 1, "p1", 20.0, 2.0),
                ("o6", 1, "p1", 999.0, 99.0),
            ],
        )
        # Multiple payments on o1/o2 must not multiply item-grain sums.
        conn.executemany(
            """INSERT INTO order_payments
               (order_id, payment_sequential, payment_type, payment_installments, payment_value)
               VALUES (?, ?, 'credit_card', 1, ?)""",
            [("o1", 1, 50.0), ("o1", 2, 50.0), ("o2", 1, 25.0), ("o2", 2, 25.0)],
        )


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def metric(rows: list[dict], name: str, period: str = "all") -> dict:
    matches = [row for row in rows if row["kpi_name"] == name and row["period"] == period]
    assert len(matches) == 1
    return matches[0]


def test_csv_contracts_and_item_payment_anti_inflation(tmp_path: Path):
    db_path, output_dir = tmp_path / "db" / "olist.sqlite", tmp_path / "out"
    create_database(db_path)
    counts, returned = generate_kpis(db_path=db_path, output_dir=output_dir)

    kpi_header, kpi_rows = read_csv(output_dir / "sql_kpis.csv")
    category_header, category_rows = read_csv(output_dir / "sql_category_item_value.csv")
    assert kpi_header == KPI_HEADER
    assert category_header == CATEGORY_HEADER
    assert counts == {"kpi_rows": 32, "category_rows": 5}
    assert len(returned) == len(kpi_rows) == 32
    assert all(row["definition_version"] == "v1" for row in kpi_rows + category_rows)
    assert all(
        period == "all" or date.fromisoformat(period + "-01").strftime("%Y-%m") == period
        for period in {row["period"] for row in kpi_rows + category_rows}
    )
    assert all(Decimal(row["item_value_brl"]).is_finite() for row in category_rows)

    # Two items and two payments for one order do not create an MxN sum.
    assert Decimal(metric(kpi_rows, "item_value_delivered")["value"]) == Decimal("195.0")
    assert Decimal(metric(kpi_rows, "freight_charged_delivered")["value"]) == Decimal("27.0")
    assert Decimal(metric(kpi_rows, "delivered_item_value_plus_freight")["value"]) == Decimal("222.0")
    assert int(metric(kpi_rows, "orders_total")["value"]) == 7
    assert int(metric(kpi_rows, "customers_unique", "2024-01")["value"]) == 2

    # Category values are at item grain, preserve unknown, and exclude canceled orders.
    all_categories = {row["category_name"]: Decimal(row["item_value_brl"])
                      for row in category_rows if row["period"] == "all"}
    assert all_categories == {"home": Decimal("120.0"), "unknown": Decimal("75.0")}
    assert sum(all_categories.values()) == Decimal(metric(kpi_rows, "item_value_delivered")["value"])


def test_period_rows_and_count_rate_nullability(tmp_path: Path):
    db_path, output_dir = tmp_path / "olist.sqlite", tmp_path / "processed"
    create_database(db_path)
    _, rows = generate_kpis(db_path, output_dir)
    _, written_rows = read_csv(output_dir / "sql_kpis.csv")
    periods = {row["period"] for row in rows}
    assert periods == {"all", "2024-01", "2024-02", "2024-03"}
    assert all(len([r for r in rows if r["period"] == p]) == 8 for p in periods)
    assert len({(r["kpi_name"], r["period"]) for r in rows}) == len(rows)

    count_row = metric(written_rows, "eligible_late_orders")
    assert count_row["value"] == "1"
    assert count_row["numerator_count"] == count_row["denominator_count"] == ""
    rate = metric(written_rows, "delay_rate_calendar")
    assert float(rate["value"]) == pytest.approx(1 / 3)
    assert (rate["numerator_count"], rate["denominator_count"]) == ("1", "3")
    january = metric(written_rows, "delay_rate_calendar", "2024-01")
    assert Decimal(january["value"]) == Decimal("0.5")
    assert (january["numerator_count"], january["denominator_count"]) == ("1", "2")


def test_delay_eligibility_uses_calendar_boundaries_and_empty_month_is_undefined(tmp_path: Path):
    db_path, output_dir = tmp_path / "olist.sqlite", tmp_path / "out"
    create_database(db_path)
    _, rows = generate_kpis(db_path, output_dir)

    # o1 delivered on the promised calendar date despite the time of day;
    # o2 is late; o3 promise predates purchase, o4 actual predates purchase,
    # and o7 has an invalid promise date. Only o1/o2/o5 enter the denominator.
    all_rate = metric(rows, "delay_rate_calendar")
    assert (all_rate["numerator_count"], all_rate["denominator_count"]) == (1, 3)
    february = metric(rows, "delay_rate_calendar", "2024-02")
    assert (february["value"], february["numerator_count"], february["denominator_count"]) == (0.0, 0, 1)
    march = metric(rows, "delay_rate_calendar", "2024-03")
    assert march["value"] == ""
    assert (march["numerator_count"], march["denominator_count"]) == (0, 0)


def test_empty_database_writes_headers_zero_counts_and_undefined_rate(tmp_path: Path):
    db_path, output_dir = tmp_path / "empty.sqlite", tmp_path / "out"
    create_database(db_path, empty=True)
    counts, rows = generate_kpis(db_path, output_dir)
    kpi_header, written = read_csv(output_dir / "sql_kpis.csv")
    category_header, categories = read_csv(output_dir / "sql_category_item_value.csv")
    assert kpi_header == KPI_HEADER and category_header == CATEGORY_HEADER
    assert counts == {"kpi_rows": 8, "category_rows": 0}
    assert len(written) == 8 and len(categories) == 0
    assert all(metric(rows, name)["value"] == 0 for name in [
        "orders_total", "customers_unique", "delivered_orders", "eligible_late_orders"
    ])
    assert all(metric(rows, name)["numerator_count"] == "" for name in [
        "orders_total", "eligible_late_orders"
    ])
    rate = metric(rows, "delay_rate_calendar")
    assert rate["value"] == ""
    assert (rate["numerator_count"], rate["denominator_count"]) == (0, 0)


def test_missing_database_does_not_create_output_files(tmp_path: Path):
    output_dir = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        generate_kpis(tmp_path / "missing.sqlite", output_dir)
    assert not output_dir.exists()


def test_second_staged_csv_write_failure_preserves_existing_pair(tmp_path: Path, monkeypatch):
    db_path, output_dir = tmp_path / "olist.sqlite", tmp_path / "out"
    create_database(db_path)
    generate_kpis(db_path, output_dir)
    kpi_path = output_dir / "sql_kpis.csv"
    category_path = output_dir / "sql_category_item_value.csv"
    kpi_path.write_bytes(b"previous KPI generation\n")
    category_path.write_bytes(b"previous category generation\n")
    original_kpi = kpi_path.read_bytes()
    original_category = category_path.read_bytes()

    import src.sql.business_kpis as business_kpis

    real_writerows = business_kpis.csv.DictWriter.writerows

    def fail_second_staged_file(writer, rows):
        if writer.fieldnames == CATEGORY_HEADER:
            raise OSError("simulated second CSV write failure")
        return real_writerows(writer, rows)

    monkeypatch.setattr(business_kpis.csv.DictWriter, "writerows", fail_second_staged_file)
    with pytest.raises(OSError, match="simulated second CSV write failure"):
        generate_kpis(db_path, output_dir)

    assert kpi_path.read_bytes() == original_kpi
    assert category_path.read_bytes() == original_category
    assert sorted(path.name for path in output_dir.iterdir()) == [
        "sql_category_item_value.csv", "sql_kpis.csv"
    ]


def test_second_replace_failure_rolls_back_first_destination(tmp_path: Path, monkeypatch):
    db_path, output_dir = tmp_path / "olist.sqlite", tmp_path / "out"
    create_database(db_path)
    generate_kpis(db_path, output_dir)
    kpi_path = output_dir / "sql_kpis.csv"
    category_path = output_dir / "sql_category_item_value.csv"
    original_kpi = kpi_path.read_bytes()
    original_category = category_path.read_bytes()

    import src.sql.business_kpis as business_kpis

    real_replace = os.replace
    calls = 0

    def fail_second_replace(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated second replacement failure")
        return real_replace(source, destination)

    monkeypatch.setattr(business_kpis.os, "replace", fail_second_replace)
    with pytest.raises(OSError, match="simulated second replacement failure"):
        generate_kpis(db_path, output_dir)

    assert calls == 3  # first publish, failed second publish, rollback restore
    assert kpi_path.read_bytes() == original_kpi
    assert category_path.read_bytes() == original_category
    assert sorted(path.name for path in output_dir.iterdir()) == [
        "sql_category_item_value.csv", "sql_kpis.csv"
    ]


def test_rollback_failure_preserves_backup_for_manual_recovery(tmp_path: Path, monkeypatch):
    db_path, output_dir = tmp_path / "olist.sqlite", tmp_path / "out"
    create_database(db_path)
    generate_kpis(db_path, output_dir)
    kpi_path = output_dir / "sql_kpis.csv"
    category_path = output_dir / "sql_category_item_value.csv"
    kpi_path.write_bytes(b"previous KPI generation\n")
    category_path.write_bytes(b"previous category generation\n")
    original_kpi = kpi_path.read_bytes()
    original_category = category_path.read_bytes()

    import src.sql.business_kpis as business_kpis

    real_replace = os.replace
    calls = 0

    def fail_publish_and_rollback(source, destination):
        nonlocal calls
        calls += 1
        if calls in (2, 3):
            raise OSError(f"simulated replacement failure {calls}")
        return real_replace(source, destination)

    monkeypatch.setattr(business_kpis.os, "replace", fail_publish_and_rollback)
    with pytest.raises(RuntimeError, match="original KPI backup preserved at (.+)") as error:
        generate_kpis(db_path, output_dir)

    backup_path = Path(error.value.args[0].split("preserved at ", 1)[1])
    assert calls == 3
    assert backup_path.exists()
    assert backup_path.read_bytes() == original_kpi
    assert category_path.read_bytes() == original_category
    assert kpi_path.read_bytes() != original_kpi
    assert sorted(path.name for path in output_dir.iterdir()) == sorted([
        "sql_category_item_value.csv", "sql_kpis.csv", backup_path.name
    ])
