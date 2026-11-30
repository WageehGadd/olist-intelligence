"""V3-04 - Clean the Olist orders and order items."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]

DATE_COLUMNS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

FLAG_COLUMNS = [
    "delivered_missing_date",
    "carrier_before_purchase",
    "customer_before_carrier",
]

ORDERS_COLUMNS = [
    "order_id", "customer_id", "order_status",
    "purchase_ts", "estimated_delivery_ts", "delivered_customer_ts",
    "purchase_date", "estimated_delivery_date", "delivered_date",
    "customer_state", "row_quality_flags",
]

ITEMS_COLUMNS = [
    "order_id", "order_item_id", "product_id", "seller_id",
    "price", "freight_value", "product_category_name_english",
    "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
]

UNKNOWN = "unknown"


def clean_orders(orders, customers):
    """Return the orders file: one row per order, no row removed."""
    o = orders.copy()

    # Step 3: parse the dates
    for col in DATE_COLUMNS:
        o[col] = pd.to_datetime(o[col], format="%Y-%m-%d %H:%M:%S", errors="coerce")

    # Step 4: flag the strange rows
    o["delivered_missing_date"] = (
        (o["order_status"] == "delivered") & o["order_delivered_customer_date"].isna()
    )
    o["carrier_before_purchase"] = (
        o["order_delivered_carrier_date"] < o["order_purchase_timestamp"]
    )
    o["customer_before_carrier"] = (
        o["order_delivered_customer_date"] < o["order_delivered_carrier_date"]
    )

    # Step 5: rename, dates without time, one flags column
    o = o.rename(columns={
        "order_purchase_timestamp": "purchase_ts",
        "order_estimated_delivery_date": "estimated_delivery_ts",
        "order_delivered_customer_date": "delivered_customer_ts",
    })
    o["purchase_date"] = o["purchase_ts"].dt.strftime("%Y-%m-%d")
    o["estimated_delivery_date"] = o["estimated_delivery_ts"].dt.strftime("%Y-%m-%d")
    o["delivered_date"] = o["delivered_customer_ts"].dt.strftime("%Y-%m-%d")
    o["row_quality_flags"] = [
        ";".join(name for name, hit in zip(FLAG_COLUMNS, row) if hit)
        for row in o[FLAG_COLUMNS].itertuples(index=False)
    ]

    # Step 6: add the customer state
    o = o.merge(
        customers[["customer_id", "customer_state"]],
        on="customer_id", how="left", validate="one_to_one",
    )

    # Step 7: keep the contract columns
    return o[ORDERS_COLUMNS]


def clean_products(products, translation):
    """Return one row per product with the English category and size columns."""
    category_missing = products["product_category_name"].isna()

    mapping = (
        translation.drop_duplicates("product_category_name")
        .set_index("product_category_name")["product_category_name_english"]
    )
    english = products["product_category_name"].map(mapping)

    info = products[[
        "product_id", "product_weight_g",
        "product_length_cm", "product_height_cm", "product_width_cm",
    ]].copy()
    info["product_category_name_english"] = english.fillna(UNKNOWN)
    return info


def build_order_items(items, product_info):
    """Return the items file: one row per item, no row removed."""
    i = items.copy()

    for col in ["price", "freight_value"]:
        i[col] = pd.to_numeric(i[col], errors="coerce")

    out = i.merge(product_info, on="product_id", how="left", validate="many_to_one")
    return out[ITEMS_COLUMNS]
def _check(condition, message):
    """Stop the script if a safety check fails."""
    if not condition:
        raise ValueError(f"Check failed: {message}")


def load_raw(raw_dir):
    """Read the 5 original CSV files (they are only read, never changed)."""
    raw_dir = Path(raw_dir)
    return {
        "orders": pd.read_csv(
            raw_dir / "olist_orders_dataset.csv",
            dtype={"order_id": "string", "customer_id": "string"},
        ),
        "items": pd.read_csv(
            raw_dir / "olist_order_items_dataset.csv",
            dtype={"order_id": "string", "product_id": "string", "seller_id": "string"},
        ),
        "customers": pd.read_csv(
            raw_dir / "olist_customers_dataset.csv",
            dtype={"customer_id": "string", "customer_unique_id": "string",
                   "customer_zip_code_prefix": "string"},
        ),
        "products": pd.read_csv(
            raw_dir / "olist_products_dataset.csv",
            dtype={"product_id": "string"},
        ),
        "translation": pd.read_csv(raw_dir / "product_category_name_translation.csv"),
    }


def run(raw_dir, out_dir):
    """Read, clean, check, save the two files and a small report."""
    raw = load_raw(raw_dir)

    orders_out = clean_orders(raw["orders"], raw["customers"])
    product_info = clean_products(raw["products"], raw["translation"])
    items_out = build_order_items(raw["items"], product_info)

    # safety checks: nothing lost, grains respected, totals unchanged
    _check(len(orders_out) == len(raw["orders"]), "orders row count changed")
    _check(orders_out["order_id"].is_unique, "order_id is not unique")
    _check(orders_out["customer_state"].notna().all(), "some orders have no state")
    _check(len(items_out) == len(raw["items"]), "items row count changed")
    _check(not items_out.duplicated(["order_id", "order_item_id"]).any(),
           "duplicate (order_id, order_item_id)")
    _check(items_out["order_id"].isin(orders_out["order_id"]).all(),
           "some items belong to an unknown order")
    _check(items_out["product_category_name_english"].notna().all(),
           "missing English category")
    for col in ["price", "freight_value"]:
        _check(bool(np.isclose(items_out[col].sum(), raw["items"][col].sum())),
               f"total {col} changed")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    orders_out.to_csv(out_dir / "orders_clean.csv", index=False, encoding="utf-8")
    items_out.to_csv(out_dir / "order_items_clean.csv", index=False, encoding="utf-8")

    report = {
        "orders_rows": int(len(orders_out)),
        "order_items_rows": int(len(items_out)),
        "flag_counts": {
            name: int(orders_out["row_quality_flags"].str.contains(name).sum())
            for name in FLAG_COLUMNS
        },
        "items_unknown_category": int(
            (items_out["product_category_name_english"] == UNKNOWN).sum()
        ),
        "items_zero_freight": int((items_out["freight_value"] == 0).sum()),
    }
    (out_dir / "cleaning_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description="Create the two cleaned Olist files")
    parser.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw",
                        help="folder that has the original CSV files")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "processed",
                        help="where to save the cleaned files")
    args = parser.parse_args()

    report = run(args.raw_dir, args.out_dir)
    print(json.dumps(report, indent=2))
    print("Files saved to:", args.out_dir.resolve())


if __name__ == "__main__":
    main()