"""Tests for src/data/eda.py, using a tiny invented dataset (not Olist data)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "data"))
import eda  # noqa: E402


def make_clean_files(folder):
    """Write two small cleaned files with the cases we want to test."""
    orders = pd.DataFrame({
        "order_id": ["o1", "o2", "o3", "o4"],
        "customer_id": ["c1", "c2", "c3", "c4"],
        "order_status": ["delivered", "delivered", "canceled", "delivered"],
        "purchase_date": ["2018-01-10", "2018-01-20", "2018-03-05", "2018-03-06"],
    })
    items = pd.DataFrame({
        "order_id": ["o1", "o1", "o2", "o3", "o4", "o4"],
        "order_item_id": [1, 2, 1, 1, 1, 2],
        "product_id": ["p1", "p2", "p3", "p4", "p5", "p6"],
        "seller_id": ["s1"] * 6,
        # prices on the limits of the groups: 24.99, 25, 500, and one very high
        "price": [24.99, 25.0, 500.0, 10.0, 249.99, 1000.0],
        "freight_value": [5.0, 0.0, 6.0, 7.0, 8.0, 9.0],
        "product_category_name_english": ["baby", "baby", "auto", "auto", "unknown", "baby"],
    })
    orders.to_csv(folder / "orders_clean.csv", index=False)
    items.to_csv(folder / "order_items_clean.csv", index=False)


@pytest.fixture()
def data(tmp_path):
    make_clean_files(tmp_path)
    orders, items = eda.read_clean_files(tmp_path)
    return orders, items


def test_category_counts_use_delivered_orders_only(data):
    orders, items = data
    result = eda.category_item_counts(items, orders)
    counts = dict(zip(result["category_name"], result["item_count"]))
    # o3 is canceled, so its "auto" item is not counted
    assert counts == {"baby": 3, "auto": 1, "unknown": 1}


def test_category_total_is_the_number_of_delivered_items(data):
    orders, items = data
    result = eda.category_item_counts(items, orders)
    assert result["item_count"].sum() == 5


def test_category_sort_order_and_columns(data):
    orders, items = data
    result = eda.category_item_counts(items, orders)
    assert list(result.columns) == eda.CATEGORY_COLUMNS
    # the same count (1): the names are sorted A to Z
    assert list(result["category_name"]) == ["baby", "auto", "unknown"]
    assert set(result["population"]) == {"delivered_order_items"}
    assert set(result["definition_version"]) == {"v1"}


def test_price_group_boundaries(data):
    _, items = data
    result = eda.item_price_distribution(items).set_index("bin_label")["item_count"]
    assert result["0-25"] == 2       # 24.99 and 10.0
    assert result["25-50"] == 1      # 25 goes in 25-50, not in 0-25
    assert result["100-250"] == 1    # 249.99
    assert result["500+"] == 2       # 500 goes in 500+, and 1000
    assert result["250-500"] == 0


def test_price_distribution_columns_and_open_last_group(data):
    _, items = data
    result = eda.item_price_distribution(items)
    assert list(result.columns) == eda.PRICE_COLUMNS
    assert len(result) == 6
    assert result["bin_upper_brl"].isna().sum() == 1
    assert pd.isna(result.loc[result["bin_label"] == "500+", "bin_upper_brl"]).all()
    assert set(result["population"]) == {"all_items_finite_nonnegative_price"}


def test_price_distribution_excludes_invalid_prices(data):
    _, items = data
    bad = pd.concat([items, pd.DataFrame({"price": [np.nan, -5.0, np.inf]})], ignore_index=True)
    result = eda.item_price_distribution(bad)
    assert result["item_count"].sum() == len(items)


def test_price_total_is_all_valid_items(data):
    _, items = data
    assert eda.item_price_distribution(items)["item_count"].sum() == len(items)


def test_no_ids_in_the_output_files(data):
    orders, items = data
    for table in [eda.category_item_counts(items, orders), eda.item_price_distribution(items)]:
        assert not any("id" in col.split("_") for col in table.columns)


def test_summary_months_include_months_without_orders(data):
    orders, items = data
    summary = eda.build_summary(items, orders)
    months = summary["orders_in_each_month"]
    assert months == {"2018-01": 2, "2018-02": 0, "2018-03": 2}
    assert sum(months.values()) == len(orders)


def test_summary_item_value_uses_delivered_orders(data):
    orders, items = data
    value = eda.build_summary(items, orders)["item_value_delivered_in_each_month_brl"]
    assert value["2018-01"] == pytest.approx(24.99 + 25.0 + 500.0)
    assert value["2018-02"] == 0
    assert value["2018-03"] == pytest.approx(249.99 + 1000.0)  # the canceled item is not counted


def test_summary_items_per_order(data):
    orders, items = data
    summary = eda.build_summary(items, orders)
    assert summary["orders_with_items"] == 4
    assert summary["items_per_order_counts"] == {"1": 2, "2": 2}
    assert summary["items_per_order_max"] == 2


def test_run_saves_the_files_and_is_deterministic(tmp_path):
    make_clean_files(tmp_path)
    eda.run(tmp_path)
    first = {n: (tmp_path / n).read_text(encoding="utf-8") for n in [
        "eda_category_item_counts.csv", "eda_item_price_distribution.csv"]}
    eda.run(tmp_path)
    for name, text in first.items():
        assert (tmp_path / name).read_text(encoding="utf-8") == text
    header = (tmp_path / "eda_item_price_distribution.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header == "bin_label,bin_lower_brl,bin_upper_brl,item_count,population,definition_version"
    assert json.loads((tmp_path / "eda_summary.json").read_text(encoding="utf-8"))["orders_with_items"] == 4
