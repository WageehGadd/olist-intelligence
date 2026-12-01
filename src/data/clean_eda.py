"""V3-04 - Clean the Olist orders and order items.

Reads the original CSV files (never changes them), keeps one row per order and
one row per order item, and writes two ignored output files plus a JSON report
that counts every coercion, duplicate, and unmatched value.

Timestamps are parsed as source-naive values. The source does not declare a
timezone, so no conversion is applied.
"""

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

# The four product dimension columns are optional in Shared Contracts v1
# (nulls preserved). They are kept so the items file carries product size data.
ITEMS_COLUMNS = [
    "order_id", "order_item_id", "product_id", "seller_id",
    "price", "freight_value", "product_category_name_english",
    "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
]

UNKNOWN = "unknown"


def _check(condition, message):
    """Stop the script if a safety check fails."""
    if not condition:
        raise ValueError(f"Check failed: {message}")


def _count(stats, key):
    """Add 1 to a counter in the stats dict, if a dict was given."""
    if stats is not None:
        stats[key] = stats.get(key, 0) + 1


def parse_dates(series, name, stats=None):
    """Parse one timestamp column. Count non-empty values that cannot be parsed."""
    parsed = pd.to_datetime(series, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    failures = int((series.notna() & parsed.isna()).sum())
    if stats is not None:
        stats.setdefault("date_parse_failures", {})[name] = failures
    return parsed


def parse_numbers(series, name, stats=None):
    """Convert one numeric column. Count non-empty values that cannot be read as numbers."""
    parsed = pd.to_numeric(series, errors="coerce")
    failures = int((series.notna() & parsed.isna()).sum())
    if stats is not None:
        stats.setdefault("number_parse_failures", {})[name] = failures
    return parsed


def dedupe(df, key, name, stats=None):
    """Remove exact duplicate rows (keep the first). Stop if a key repeats with different content.

    Rule: exact duplicate rows are removed and counted. A repeated key with
    different content cannot be resolved safely, so the run stops.
    """
    exact = df.duplicated(keep="first")
    out = df[~exact].reset_index(drop=True)
    conflicting = out.duplicated(subset=key, keep=False)
    _check(not conflicting.any(),
           f"{name}: {int(conflicting.sum())} rows repeat a key with different content")
    if stats is not None:
        stats[f"{name}_exact_duplicates_removed"] = int(exact.sum())
    return out


def clean_orders(orders, customers, stats=None):
    """Return the orders file: one row per order, no row removed."""
    o = orders.copy()

    # Step 3: parse the dates
    for col in DATE_COLUMNS:
        o[col] = parse_dates(o[col], col, stats)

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

    # Step 6: add the customer state (a missing customer stays missing and is counted)
    o = o.merge(
        customers[["customer_id", "customer_state"]],
        on="customer_id", how="left", validate="one_to_one",
    )
    if stats is not None:
        stats["orders_without_customer_row"] = int(o["customer_state"].isna().sum())

    # Step 7: keep the contract columns
    return o[ORDERS_COLUMNS]


def clean_products(products, translation):
    """Return one row per product with the English category and size columns."""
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


def build_order_items(items, product_info, stats=None):
    """Return the items file: one row per item, no row removed.

    An item whose product is not in the products file gets the category
    `unknown` (and its dimension columns stay empty). Counted in `stats`.
    """
    i = items.copy()

    for col in ["price", "freight_value"]:
        i[col] = parse_numbers(i[col], col, stats)

    if stats is not None:
        unmatched = ~i["product_id"].isin(product_info["product_id"])
        stats["items_unmatched_product"] = int(unmatched.sum())

    out = i.merge(product_info, on="product_id", how="left", validate="many_to_one")
    out["product_category_name_english"] = out["product_category_name_english"].fillna(UNKNOWN)
    return out[ITEMS_COLUMNS]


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
    """Read, clean, check, save the two files and a JSON report."""
    raw = load_raw(raw_dir)
    stats = {
        "orders_input_rows": int(len(raw["orders"])),
        "items_input_rows": int(len(raw["items"])),
        "products_input_rows": int(len(raw["products"])),
        "customers_input_rows": int(len(raw["customers"])),
        "products_missing_category": int(raw["products"]["product_category_name"].isna().sum()),
    }

    orders_in = dedupe(raw["orders"], ["order_id"], "orders", stats)
    items_in = dedupe(raw["items"], ["order_id", "order_item_id"], "items", stats)

    orders_out = clean_orders(orders_in, raw["customers"], stats)
    product_info = clean_products(raw["products"], raw["translation"])
    items_out = build_order_items(items_in, product_info, stats)

    # safety checks: nothing lost, grains respected, totals unchanged
    _check(len(orders_out) == len(orders_in), "orders row count changed")
    _check(orders_out["order_id"].is_unique, "order_id is not unique")
    _check(len(items_out) == len(items_in), "items row count changed")
    _check(not items_out.duplicated(["order_id", "order_item_id"]).any(),
           "duplicate (order_id, order_item_id)")
    _check(items_out["order_id"].isin(orders_out["order_id"]).all(),
           "some items belong to an unknown order")
    _check(items_out["product_category_name_english"].notna().all(),
           "missing English category")
    for col in ["price", "freight_value"]:
        expected = pd.to_numeric(items_in[col], errors="coerce").sum()
        _check(bool(np.isclose(items_out[col].sum(), expected)),
               f"total {col} changed")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    orders_out.to_csv(out_dir / "orders_clean.csv", index=False, encoding="utf-8")
    items_out.to_csv(out_dir / "order_items_clean.csv", index=False, encoding="utf-8")

    stats.update({
        "orders_output_rows": int(len(orders_out)),
        "items_output_rows": int(len(items_out)),
        "orders_null_counts": {c: int(orders_out[c].isna().sum()) for c in ORDERS_COLUMNS},
        "items_null_counts": {c: int(items_out[c].isna().sum()) for c in ITEMS_COLUMNS},
        "flag_counts": {
            name: int(orders_out["row_quality_flags"].str.contains(name).sum())
            for name in FLAG_COLUMNS
        },
        "items_unknown_category": int(
            (items_out["product_category_name_english"] == UNKNOWN).sum()
        ),
        "items_zero_freight": int((items_out["freight_value"] == 0).sum()),
    })
    stats["items_null_price_or_freight"] = int(
        (items_out["price"].isna() | items_out["freight_value"].isna()).sum()
    )

    (out_dir / "cleaning_report.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8"
    )
    return stats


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
