"""V3-05: EDA outputs (chart-ready files and a small summary).

It reads the two cleaned files made by clean_eda.py and saves, in the same folder:
    eda_category_item_counts.csv     items of delivered orders in each category
    eda_item_price_distribution.csv  items in six fixed price groups (BRL)
    eda_summary.json                 numbers used in docs/eda/findings.md

How to run, from the project folder:
    python src/data/eda.py --data-dir data/processed

Notes:
    - These files describe the data. They are not shared KPI values (Hamza publishes those).
    - Item counts are counts of item rows, not orders.
    - The generated files are not committed to Git.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

# price groups of the shared contract: lower limit included, upper limit excluded
BIN_EDGES = [0, 25, 50, 100, 250, 500, np.inf]
BIN_LABELS = ["0-25", "25-50", "50-100", "100-250", "250-500", "500+"]

CATEGORY_COLUMNS = ["category_name", "item_count", "population", "definition_version"]
PRICE_COLUMNS = [
    "bin_label", "bin_lower_brl", "bin_upper_brl",
    "item_count", "population", "definition_version",
]


def read_clean_files(data_dir):
    """Read the two cleaned files (IDs are read as text)."""
    data_dir = Path(data_dir)
    orders = pd.read_csv(
        data_dir / "orders_clean.csv",
        dtype={"order_id": "string", "customer_id": "string"},
    )
    items = pd.read_csv(
        data_dir / "order_items_clean.csv",
        dtype={"order_id": "string", "product_id": "string", "seller_id": "string"},
    )
    return orders, items


def category_item_counts(items, orders):
    """Number of items in each English category, for items of delivered orders only."""
    # the items file has no order status, so we add it (many items, one order)
    items_status = items.merge(
        orders[["order_id", "order_status"]],
        on="order_id", how="left", validate="many_to_one",
    )
    delivered = items_status[items_status["order_status"] == "delivered"]

    counts = (
        delivered.groupby("product_category_name_english")
        .size()
        .reset_index(name="item_count")
        .rename(columns={"product_category_name_english": "category_name"})
    )
    counts["population"] = "delivered_order_items"
    counts["definition_version"] = "v1"

    # most items first, then category name A to Z
    counts = counts.sort_values(["item_count", "category_name"], ascending=[False, True])
    return counts.reset_index(drop=True)[CATEGORY_COLUMNS]


def item_price_distribution(items):
    """Number of items in each price group, for all items with a valid price."""
    price = items["price"]
    valid_prices = price[np.isfinite(price) & (price >= 0)]

    # right=False: the lower limit is included, so a price of 25 goes in 25-50
    groups = pd.cut(valid_prices, bins=BIN_EDGES, labels=BIN_LABELS, right=False)
    counts = groups.value_counts(sort=False).reindex(BIN_LABELS, fill_value=0)

    table = pd.DataFrame({
        "bin_label": BIN_LABELS,
        "bin_lower_brl": [float(x) for x in BIN_EDGES[:-1]],
        "bin_upper_brl": [float(x) for x in BIN_EDGES[1:-1]] + [np.nan],  # last group is open
        "item_count": counts.values.astype(int),
    })
    table["population"] = "all_items_finite_nonnegative_price"
    table["definition_version"] = "v1"
    return table[PRICE_COLUMNS]


def build_summary(items, orders):
    """Numbers used in the findings (descriptive only, not KPI values)."""
    summary = {}

    # orders and item value in each purchase month (every month, zero if no data)
    month = orders["purchase_date"].str[:7].dropna()
    all_months = pd.period_range(month.min(), month.max(), freq="M").astype(str)
    orders_month = orders.assign(purchase_month=orders["purchase_date"].str[:7])

    monthly_orders = orders_month.groupby("purchase_month").size().reindex(all_months, fill_value=0)
    summary["orders_in_each_month"] = {k: int(v) for k, v in monthly_orders.items()}

    delivered_orders = orders_month[orders_month["order_status"] == "delivered"]
    delivered_items = items.merge(
        delivered_orders[["order_id", "purchase_month"]],
        on="order_id", how="inner", validate="many_to_one",
    )
    monthly_value = delivered_items.groupby("purchase_month")["price"].sum().reindex(all_months, fill_value=0)
    summary["item_value_delivered_in_each_month_brl"] = {k: round(float(v), 2) for k, v in monthly_value.items()}

    # number of items in each order
    per_order = items.groupby("order_id").size()
    summary["orders_with_items"] = int(len(per_order))
    summary["items_per_order_counts"] = {str(k): int(v) for k, v in per_order.value_counts().sort_index().items()}
    summary["items_per_order_max"] = int(per_order.max())

    # freight value (IQR method)
    freight = items["freight_value"]
    q1, q3 = freight.quantile(0.25), freight.quantile(0.75)
    lower, upper = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    summary["freight"] = {
        "median": round(float(freight.median()), 2),
        "mean": round(float(freight.mean()), 2),
        "max": round(float(freight.max()), 2),
        "lower_limit": round(float(lower), 3),
        "upper_limit": round(float(upper), 3),
        "below_lower_limit": int((freight < lower).sum()),
        "above_upper_limit": int((freight > upper).sum()),
        "zero_freight": int((freight == 0).sum()),
    }
    return summary


def run(data_dir):
    """Make and save the files. Returns the three results."""
    data_dir = Path(data_dir)
    orders, items = read_clean_files(data_dir)

    categories = category_item_counts(items, orders)
    prices = item_price_distribution(items)
    summary = build_summary(items, orders)

    categories.to_csv(data_dir / "eda_category_item_counts.csv", index=False, encoding="utf-8")
    prices.to_csv(data_dir / "eda_item_price_distribution.csv", index=False, encoding="utf-8")
    with open(data_dir / "eda_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    return categories, prices, summary


def main():
    parser = argparse.ArgumentParser(description="Make the EDA files (V3-05).")
    parser.add_argument("--data-dir", default="data/processed", help="folder with the cleaned files")
    args = parser.parse_args()

    categories, prices, _ = run(args.data_dir)
    print("eda_category_item_counts.csv rows:", len(categories))
    print("eda_item_price_distribution.csv rows:", len(prices))


if __name__ == "__main__":
    main()
