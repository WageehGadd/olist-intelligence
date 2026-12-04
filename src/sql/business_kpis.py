from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data" / "local" / "olist.sqlite"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
KPI_FILE = OUTPUT_DIR / "sql_kpis.csv"
CATEGORY_FILE = OUTPUT_DIR / "sql_category_item_value.csv"
DEFINITION_VERSION = "v1"


def month_expression(column: str) -> str:
    return f"substr({column}, 1, 7)"


def generate_kpis(db_path: Path = DB_PATH) -> tuple[dict[str, int], list[dict]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    periods = ["all"]
    periods.extend(
        row[0]
        for row in conn.execute(
            """
            SELECT DISTINCT substr(order_purchase_timestamp, 1, 7) AS period
            FROM orders
            WHERE order_purchase_timestamp IS NOT NULL
            ORDER BY period
            """
        )
    )

    rows: list[dict] = []

    for period in periods:
        if period == "all":
            period_filter = ""
            month_params: tuple = ()
        else:
            period_filter = """
                AND substr(order_purchase_timestamp, 1, 7) = ?
            """
            month_params = (period,)

        # Count distinct source orders.
        orders_total = conn.execute(
            f"""
            SELECT COUNT(DISTINCT order_id)
            FROM orders
            WHERE 1 = 1 {period_filter}
            """,
            month_params,
        ).fetchone()[0]

        # Count unique customers attached to the selected orders.
        customers_unique = conn.execute(
            f"""
            SELECT COUNT(DISTINCT c.customer_unique_id)
            FROM orders o
            JOIN customers c USING (customer_id)
            WHERE 1 = 1 {period_filter.replace("order_purchase_timestamp", "o.order_purchase_timestamp")}
            """,
            month_params,
        ).fetchone()[0]

        # Count delivered orders.
        delivered_orders = conn.execute(
            f"""
            SELECT COUNT(DISTINCT order_id)
            FROM orders
            WHERE order_status = 'delivered' {period_filter}
            """,
            month_params,
        ).fetchone()[0]

        # Sum delivered-order item prices and freight separately.
        item_totals = conn.execute(
            f"""
            SELECT
                COALESCE(SUM(i.price), 0) AS item_value,
                COALESCE(SUM(i.freight_value), 0) AS freight
            FROM orders o
            JOIN order_items i USING (order_id)
            WHERE o.order_status = 'delivered' {period_filter.replace("order_purchase_timestamp", "o.order_purchase_timestamp")}
            """,
            month_params,
        ).fetchone()

        item_value_delivered = float(item_totals["item_value"])
        freight_delivered = float(item_totals["freight"])

        # Eligible delivered orders:
        # - valid purchase and actual dates
        # - estimated date on/after purchase calendar date
        # - actual date on/after purchase calendar date
        delivery_population = conn.execute(
            f"""
            WITH eligible AS (
                SELECT
                    o.order_id,
                    o.order_purchase_timestamp,
                    o.order_estimated_delivery_date,
                    o.order_delivered_customer_date,
                    CASE
                        WHEN date(o.order_delivered_customer_date)
                             > date(o.order_estimated_delivery_date)
                        THEN 1 ELSE 0
                    END AS is_late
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
                  {period_filter.replace("order_purchase_timestamp", "o.order_purchase_timestamp")}
            )
            SELECT
                COUNT(*) AS denominator,
                SUM(is_late) AS numerator
            FROM eligible
            """,
            month_params,
        ).fetchone()

        denominator = int(delivery_population["denominator"])
        numerator = int(delivery_population["numerator"] or 0)
        delay_rate = numerator / denominator if denominator else None

        kpis = [
            ("orders_total", orders_total, "orders", "all source orders", None, None),
            ("customers_unique", customers_unique, "customers", "customers attached to selected orders", None, None),
            ("delivered_orders", delivered_orders, "orders", "delivered orders", None, None),
            ("item_value_delivered", item_value_delivered, "BRL", "delivered-order items", None, None),
            ("freight_charged_delivered", freight_delivered, "BRL", "delivered-order items", None, None),
            (
                "delivered_item_value_plus_freight",
                item_value_delivered + freight_delivered,
                "BRL",
                "item-value proxy, not revenue or profit",
                None,
                None,
            ),
            (
                "eligible_late_orders",
                numerator,
                "orders",
                "eligible delivered orders",
                numerator,
                denominator,
            ),
            (
                "delay_rate_calendar",
                delay_rate,
                "fraction",
                "eligible delivered orders",
                numerator,
                denominator,
            ),
        ]

        for name, value, unit, population, numerator_count, denominator_count in kpis:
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

    conn.close()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with KPI_FILE.open("w", encoding="utf-8", newline="") as stream:
        fieldnames = [
            "kpi_name",
            "period",
            "value",
            "unit",
            "population",
            "numerator_count",
            "denominator_count",
            "definition_version",
        ]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    category_rows: list[dict] = []
    category_periods = ["all"] + [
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

    for period in category_periods:
        if period == "all":
            period_filter = ""
            params: tuple = ()
        else:
            period_filter = """
                AND substr(o.order_purchase_timestamp, 1, 7) = ?
            """
            params = (period,)

        result = conn.execute(
            f"""
            SELECT
                COALESCE(t.product_category_name_english, 'unknown') AS category_name,
                SUM(i.price) AS item_value_brl
            FROM orders o
            JOIN order_items i USING (order_id)
            JOIN products p USING (product_id)
            LEFT JOIN product_category_name_translation t
              USING (product_category_name)
            WHERE o.order_status = 'delivered'
              {period_filter}
            GROUP BY COALESCE(t.product_category_name_english, 'unknown')
            ORDER BY category_name
            """,
            params,
        )

        for row in result:
            category_rows.append(
                {
                    "period": period,
                    "category_name": row["category_name"],
                    "item_value_brl": float(row["item_value_brl"]),
                    "definition_version": DEFINITION_VERSION,
                }
            )

    conn.close()

    with CATEGORY_FILE.open("w", encoding="utf-8", newline="") as stream:
        fieldnames = [
            "period",
            "category_name",
            "item_value_brl",
            "definition_version",
        ]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(category_rows)

    return {"kpi_rows": len(rows), "category_rows": len(category_rows)}, rows


if __name__ == "__main__":
    counts, _ = generate_kpis()
    print(f"Generated {KPI_FILE}")
    print(f"Generated {CATEGORY_FILE}")
    print(counts)