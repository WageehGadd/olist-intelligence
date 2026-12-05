"""Generate the authoritative V3-03 business KPI CSVs from local SQLite."""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data" / "local" / "olist.sqlite"
DEFAULT_OUTPUT_DIR = Path("data/processed")
DEFINITION_VERSION = "v1"

KPI_HEADER = [
    "kpi_name", "period", "value", "unit", "population",
    "numerator_count", "denominator_count", "definition_version",
]
CATEGORY_HEADER = ["period", "category_name", "item_value_brl", "definition_version"]


def _periods(conn: sqlite3.Connection) -> list[str]:
    months = [
        row[0]
        for row in conn.execute(
            """
            SELECT DISTINCT substr(order_purchase_timestamp, 1, 7)
            FROM orders
            WHERE order_purchase_timestamp IS NOT NULL
            ORDER BY 1
            """
        )
    ]
    return ["all", *months]


def _month_clause(period: str, alias: str = "o") -> tuple[str, tuple[str, ...]]:
    if period == "all":
        return "", ()
    return f"AND substr({alias}.order_purchase_timestamp, 1, 7) = ?", (period,)


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    return conn.execute(sql, params).fetchone()[0]


def _build_kpi_rows(conn: sqlite3.Connection, periods: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for period in periods:
        clause, params = _month_clause(period)

        # Order and customer counts stay at order grain; customer identity is
        # customer_unique_id, counted once within the selected order population.
        orders_total = _scalar(
            conn,
            f"SELECT COUNT(DISTINCT order_id) FROM orders o WHERE 1=1 {clause}",
            params,
        )
        customers_unique = _scalar(
            conn,
            f"""
            SELECT COUNT(DISTINCT c.customer_unique_id)
            FROM orders o JOIN customers c USING (customer_id)
            WHERE 1=1 {clause}
            """,
            params,
        )
        delivered_orders = _scalar(
            conn,
            f"""
            SELECT COUNT(DISTINCT order_id) FROM orders o
            WHERE o.order_status = 'delivered' {clause}
            """,
            params,
        )

        # Item measures use item grain and never join to raw payments.
        item_value, freight_value = conn.execute(
            f"""
            SELECT COALESCE(SUM(i.price), 0), COALESCE(SUM(i.freight_value), 0)
            FROM orders o JOIN order_items i USING (order_id)
            WHERE o.order_status = 'delivered' {clause}
            """,
            params,
        ).fetchone()
        item_value = float(item_value)
        freight_value = float(freight_value)

        # The delivery KPI alone uses the eligibility exclusions in the frozen
        # contract. SQLite date() compares calendar dates, not timestamp times.
        numerator, denominator = conn.execute(
            f"""
            WITH eligible AS (
                SELECT
                    CASE WHEN date(o.order_delivered_customer_date)
                                   > date(o.order_estimated_delivery_date)
                         THEN 1 ELSE 0 END AS is_late
                FROM orders o
                WHERE o.order_status = 'delivered'
                  AND o.order_purchase_timestamp IS NOT NULL
                  AND o.order_estimated_delivery_date IS NOT NULL
                  AND o.order_delivered_customer_date IS NOT NULL
                  AND date(o.order_purchase_timestamp) IS NOT NULL
                  AND date(o.order_estimated_delivery_date) IS NOT NULL
                  AND date(o.order_delivered_customer_date) IS NOT NULL
                  AND date(o.order_estimated_delivery_date)
                      >= date(o.order_purchase_timestamp)
                  AND date(o.order_delivered_customer_date)
                      >= date(o.order_purchase_timestamp)
                  {clause}
            )
            SELECT COALESCE(SUM(is_late), 0), COUNT(*) FROM eligible
            """,
            params,
        ).fetchone()
        numerator, denominator = int(numerator), int(denominator)
        delay_rate = numerator / denominator if denominator else None

        # Count and sum rows leave numerator_count/denominator_count blank;
        # only the rate row carries its eligible population counts.
        metrics = [
            ("orders_total", orders_total, "orders", "all source orders", None, None),
            ("customers_unique", customers_unique, "customers", "customers attached to selected orders", None, None),
            ("delivered_orders", delivered_orders, "orders", "delivered orders", None, None),
            ("item_value_delivered", item_value, "BRL", "delivered-order items", None, None),
            ("freight_charged_delivered", freight_value, "BRL", "delivered-order items", None, None),
            (
                "delivered_item_value_plus_freight",
                item_value + freight_value,
                "BRL",
                "item-value proxy, not revenue or profit",
                None,
                None,
            ),
            ("eligible_late_orders", numerator, "orders", "eligible delivered orders", None, None),
            (
                "delay_rate_calendar", delay_rate, "fraction", "eligible delivered orders",
                numerator, denominator,
            ),
        ]
        for name, value, unit, population, numerator_count, denominator_count in metrics:
            rows.append(
                {
                    "kpi_name": name,
                    "period": period,
                    "value": "" if value is None else value,
                    "unit": unit,
                    "population": population,
                    "numerator_count": "" if numerator_count is None else numerator_count,
                    "denominator_count": "" if denominator_count is None else denominator_count,
                    "definition_version": DEFINITION_VERSION,
                }
            )
    return rows


def _build_category_rows(
    conn: sqlite3.Connection, periods: list[str]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for period in periods:
        clause, params = _month_clause(period)
        # Every joined dimension is one-to-one at this grain; payments are not
        # joined. COALESCE retains null and untranslated categories as unknown.
        result = conn.execute(
            f"""
            SELECT COALESCE(t.product_category_name_english, 'unknown') AS category_name,
                   SUM(i.price) AS item_value_brl
            FROM orders o
            JOIN order_items i USING (order_id)
            JOIN products p USING (product_id)
            LEFT JOIN product_category_name_translation t USING (product_category_name)
            WHERE o.order_status = 'delivered' {clause}
            GROUP BY COALESCE(t.product_category_name_english, 'unknown')
            ORDER BY category_name
            """,
            params,
        )
        rows.extend(
            {
                "period": period,
                "category_name": row["category_name"],
                "item_value_brl": float(row["item_value_brl"]),
                "definition_version": DEFINITION_VERSION,
            }
            for row in result
        )
    return rows


def _write_csv_pair(
    output_dir: Path,
    kpi_rows: list[dict[str, Any]],
    category_rows: list[dict[str, Any]],
) -> None:
    outputs = [
        ("sql_kpis.csv", KPI_HEADER, kpi_rows),
        ("sql_category_item_value.csv", CATEGORY_HEADER, category_rows),
    ]
    temporary_paths: list[Path] = []
    backup_path: Path | None = None
    rollback_failed = False
    kpi_path = output_dir / outputs[0][0]
    category_path = output_dir / outputs[1][0]
    kpi_existed = kpi_path.exists()
    try:
        # Stage both complete files in the destination directory before
        # replacing either published artifact.
        for filename, fieldnames, rows in outputs:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=output_dir,
                prefix=f".{filename}.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary_path = Path(stream.name)
                temporary_paths.append(temporary_path)
                writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="raise")
                writer.writeheader()
                writer.writerows(rows)
                stream.flush()
                os.fsync(stream.fileno())

        if kpi_existed:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=output_dir, prefix=".sql_kpis.csv.backup.",
                suffix=".tmp", delete=False,
            ) as backup_stream:
                backup_path = Path(backup_stream.name)
                temporary_paths.append(backup_path)
                with kpi_path.open("rb") as source:
                    while chunk := source.read(1024 * 1024):
                        backup_stream.write(chunk)
                backup_stream.flush()
                os.fsync(backup_stream.fileno())

        os.replace(temporary_paths[0], kpi_path)
        try:
            os.replace(temporary_paths[1], category_path)
        except Exception as publish_exc:
            try:
                if backup_path is not None:
                    os.replace(backup_path, kpi_path)
                else:
                    kpi_path.unlink(missing_ok=True)
            except Exception as rollback_exc:
                rollback_failed = backup_path is not None
                if rollback_failed:
                    raise RuntimeError(
                        "Failed to publish category CSV and rollback failed; "
                        f"original KPI backup preserved at {backup_path}"
                    ) from publish_exc
                raise RuntimeError(
                    "Failed to publish category CSV and rollback failed"
                ) from publish_exc
            raise publish_exc
    except BaseException:
        raise
    finally:
        for temporary_path in temporary_paths:
            if rollback_failed and temporary_path == backup_path:
                continue
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass


def generate_kpis(
    db_path: Path = DB_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Generate both contracted CSVs; tests can inject isolated paths."""
    db_path = Path(db_path)
    output_dir = Path(output_dir)
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    output_dir.mkdir(parents=True, exist_ok=True)

    # Open the source database read-only so KPI generation cannot mutate V3-02.
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        periods = _periods(conn)
        kpi_rows = _build_kpi_rows(conn, periods)
        category_rows = _build_category_rows(conn, periods)

    _write_csv_pair(output_dir, kpi_rows, category_rows)
    return {"kpi_rows": len(kpi_rows), "category_rows": len(category_rows)}, kpi_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate V3-03 business KPI CSVs.")
    parser.add_argument("--db-path", type=Path, default=DB_PATH)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    counts, _ = generate_kpis(args.db_path, args.output_dir)
    print(f"Generated {args.output_dir / 'sql_kpis.csv'}")
    print(f"Generated {args.output_dir / 'sql_category_item_value.csv'}")
    print(f"Rows: {counts}")


if __name__ == "__main__":
    main()
