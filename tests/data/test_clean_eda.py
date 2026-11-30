"""Tests for src/data/clean_eda.py.

All data here is tiny and INVENTED (not real Olist rows).
"""

import sys
from pathlib import Path

import pandas as pd

# let Python find the project folder, so "from src.data import clean_eda" works
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.data import clean_eda  # noqa: E402


def make_orders():
    return pd.DataFrame({
        "order_id": ["o1", "o2", "o3", "o4"],
        "customer_id": ["c1", "c2", "c3", "c4"],
        "order_status": ["delivered", "delivered", "canceled", "delivered"],
        "order_purchase_timestamp": ["2018-01-01 10:00:00", "2018-01-02 09:00:00",
                                     "2018-01-03 08:00:00", "2018-01-04 07:00:00"],
        "order_approved_at": ["2018-01-01 10:10:00", None, None, "2018-01-04 07:10:00"],
        "order_delivered_carrier_date": ["2018-01-02 10:00:00", "2018-01-01 09:00:00",
                                         None, "2018-01-06 07:00:00"],
        "order_delivered_customer_date": ["2018-01-05 12:00:00", None, None,
                                          "2018-01-05 07:00:00"],
        "order_estimated_delivery_date": ["2018-01-10 00:00:00", "2018-01-12 00:00:00",
                                          "2018-01-13 00:00:00", "2018-01-14 00:00:00"],
    })


def make_customers():
    return pd.DataFrame({
        "customer_id": ["c1", "c2", "c3", "c4"],
        "customer_unique_id": ["u1", "u1", "u2", "u3"],
        "customer_state": ["SP", "RJ", "MG", "SP"],
    })


def make_products():
    return pd.DataFrame({
        "product_id": ["p1", "p2", "p3", "p4"],
        "product_category_name": ["beleza", None, "sem_traducao", "beleza"],
        "product_weight_g": [100.0, None, 0.0, 250.0],
        "product_length_cm": [10.0, None, 20.0, 5.0],
        "product_height_cm": [5.0, None, 10.0, 5.0],
        "product_width_cm": [5.0, None, 10.0, 5.0],
    })


def make_translation():
    return pd.DataFrame({
        "product_category_name": ["beleza"],
        "product_category_name_english": ["health_beauty"],
    })


def make_items():
    return pd.DataFrame({
        "order_id": ["o1", "o1", "o2", "o4"],   # o1 has 2 items
        "order_item_id": [1, 2, 1, 1],
        "product_id": ["p1", "p2", "p3", "p4"],
        "seller_id": ["s1", "s1", "s2", "s2"],
        "shipping_limit_date": ["2018-01-02"] * 4,
        "price": [10.0, 20.0, 30.0, 0.85],
        "freight_value": [1.0, 0.0, 3.0, 4.5],
    })


def write_raw_files(raw_dir):
    # save the small invented tables as CSV files, like the original Olist files
    raw_dir.mkdir(parents=True, exist_ok=True)
    make_orders().to_csv(raw_dir / "olist_orders_dataset.csv", index=False)
    make_items().to_csv(raw_dir / "olist_order_items_dataset.csv", index=False)
    make_customers().to_csv(raw_dir / "olist_customers_dataset.csv", index=False)
    make_products().to_csv(raw_dir / "olist_products_dataset.csv", index=False)
    make_translation().to_csv(raw_dir / "product_category_name_translation.csv", index=False)


def test_orders_keep_grain_and_columns():
    out = clean_eda.clean_orders(make_orders(), make_customers())
    assert list(out.columns) == clean_eda.ORDERS_COLUMNS
    assert len(out) == 4
    assert out["order_id"].is_unique
    assert out.set_index("order_id").loc["o1", "customer_state"] == "SP"


def test_orders_flags_and_dates():
    out = clean_eda.clean_orders(make_orders(), make_customers()).set_index("order_id")

    # o1 is a normal order: no flags
    assert out.loc["o1", "row_quality_flags"] == ""
    # o2: status delivered but no delivery date, and carrier date before purchase
    assert out.loc["o2", "row_quality_flags"] == "delivered_missing_date;carrier_before_purchase"
    # o4: customer received before the carrier took the order
    assert out.loc["o4", "row_quality_flags"] == "customer_before_carrier"

    # dates without time
    assert out.loc["o1", "purchase_date"] == "2018-01-01"
    assert out.loc["o1", "estimated_delivery_date"] == "2018-01-10"
    # a missing delivery date stays missing (it is not filled)
    assert pd.isna(out.loc["o2", "delivered_date"])


def test_products_unknown_category():
    info = clean_eda.clean_products(make_products(), make_translation())
    cats = info.set_index("product_id")["product_category_name_english"]

    assert cats["p1"] == "health_beauty"   # translated
    assert cats["p2"] == "unknown"         # category was missing
    assert cats["p3"] == "unknown"         # category has no translation
    assert len(info) == 4                  # still one row per product


def test_items_stay_at_item_grain_and_totals_match():
    info = clean_eda.clean_products(make_products(), make_translation())
    out = clean_eda.build_order_items(make_items(), info)

    assert list(out.columns) == clean_eda.ITEMS_COLUMNS
    assert len(out) == 4                                            # no item lost or repeated
    assert not out.duplicated(["order_id", "order_item_id"]).any()  # one row per item
    assert out["price"].sum() == make_items()["price"].sum()        # money did not change
    assert out["freight_value"].sum() == make_items()["freight_value"].sum()
    assert out["product_category_name_english"].notna().all()


def test_run_saves_files_and_same_input_gives_same_output(tmp_path):
    write_raw_files(tmp_path / "raw")

    clean_eda.run(tmp_path / "raw", tmp_path / "out1")
    clean_eda.run(tmp_path / "raw", tmp_path / "out2")

    for name in ["orders_clean.csv", "order_items_clean.csv"]:
        first = (tmp_path / "out1" / name).read_text(encoding="utf-8")
        second = (tmp_path / "out2" / name).read_text(encoding="utf-8")
        assert first == second   # running twice gives the same file

    saved = pd.read_csv(tmp_path / "out1" / "orders_clean.csv")
    assert list(saved.columns) == clean_eda.ORDERS_COLUMNS


def test_run_stops_if_an_item_has_no_order(tmp_path):
    write_raw_files(tmp_path / "raw")

    items = make_items()
    items.loc[0, "order_id"] = "o999"   # an order that does not exist
    items.to_csv(tmp_path / "raw" / "olist_order_items_dataset.csv", index=False)

    try:
        clean_eda.run(tmp_path / "raw", tmp_path / "out")
    except ValueError as error:
        assert "Check failed" in str(error)
    else:
        raise AssertionError("run() should have stopped")