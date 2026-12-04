import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from src.sql.business_kpis import generate_kpis


def test_kpis_do_not_inflate_multiple_items_or_payments():
    with TemporaryDirectory() as directory:
        db_path = Path(directory) / "test.sqlite"
        conn = sqlite3.connect(db_path)

        conn.executescript(
            """
            CREATE TABLE customers (
                customer_id TEXT PRIMARY KEY,
                customer_unique_id TEXT
            );
            CREATE TABLE products (
                product_id TEXT PRIMARY KEY,
                product_category_name TEXT
            );
            CREATE TABLE product_category_name_translation (
                product_category_name TEXT PRIMARY KEY,
                product_category_name_english TEXT
            );
            CREATE TABLE orders (
                order_id TEXT PRIMARY KEY,
                customer_id TEXT,
                order_status TEXT,
                order_purchase_timestamp TEXT,
                order_estimated_delivery_date TEXT,
                order_delivered_customer_date TEXT
            );
            CREATE TABLE order_items (
                order_id TEXT,
                order_item_id INTEGER,
                product_id TEXT,
                price REAL,
                freight_value REAL,
                PRIMARY KEY (order_id, order_item_id)
            );
            CREATE TABLE order_payments (
                order_id TEXT,
                payment_sequential INTEGER,
                payment_value REAL,
                PRIMARY KEY (order_id, payment_sequential)
            );
            CREATE TABLE sellers (
                seller_id TEXT PRIMARY KEY
            );

            INSERT INTO customers VALUES ('c1', 'u1');
            INSERT INTO products VALUES ('p1', 'casa');
            INSERT INTO product_category_name_translation
            VALUES ('casa', 'home');

            INSERT INTO orders VALUES (
                'o1', 'c1', 'delivered', '2024-01-10 12:00:00',
                '2024-01-20', '2024-01-21'
            );

            INSERT INTO order_items VALUES
                ('o1', 1, 'p1', 100.0, 10.0),
                ('o1', 2, 'p1', 50.0, 5.0);

            INSERT INTO order_payments VALUES
                ('o1', 1, 50.0),
                ('o1', 2, 50.0);
            """
        )
        conn.commit()
        conn.close()

        counts, rows = generate_kpis(db_path)

        kpis = {row["kpi_name"]: row["value"] for row in rows if row["period"] == "all"}

        assert kpis["orders_total"] == 1
        assert kpis["customers_unique"] == 1
        assert kpis["delivered_orders"] == 1
        assert kpis["item_value_delivered"] == 150.0
        assert kpis["freight_charged_delivered"] == 15.0
        assert kpis["delivered_item_value_plus_freight"] == 165.0
        assert kpis["eligible_late_orders"] == 1
        assert kpis["delay_rate_calendar"] == 1.0