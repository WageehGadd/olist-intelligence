# V3-04 Data Quality and Cleaning Report

Scope: cleaning and profiling of the five original Olist CSV files, producing
`orders_clean.csv` and `order_items_clean.csv` as defined in Shared Contracts v1.
Source of the numbers below: one local run of `src/data/clean_eda.py` on the
original CSVs in `data/raw/`. The machine-readable counts are in
`data/processed/cleaning_report.json` (ignored, generated). No raw Olist rows
are copied into this document.

## 1. Inputs

| File | Rows | Key used | Notes |
|---|---:|---|---|
| `olist_orders_dataset.csv` | 99,441 | `order_id` | 1 row per order |
| `olist_order_items_dataset.csv` | 112,650 | (`order_id`, `order_item_id`) | 1 row per item |
| `olist_customers_dataset.csv` | 99,441 | `customer_id` | `customer_id` unique; 96,096 distinct `customer_unique_id` (repeat customers) |
| `olist_products_dataset.csv` | 32,951 | `product_id` | 610 products have no category name |
| `product_category_name_translation.csv` | 71 | `product_category_name` | unique Portuguese keys |

Read dtypes: `order_id`, `customer_id`, `product_id`, `seller_id`,
`customer_zip_code_prefix` are read as strings (never numeric). Timestamps are
read as text and parsed explicitly. Price and freight are read as text and
converted with `pd.to_numeric(errors="coerce")`.

The row counts match the T-00 baseline in the Hasnaa plan (99,441 orders,
112,650 item rows, 32,951 products, 610 products without category).

## 2. Null, duplicate, and parse-failure counts

| Check | Count | Decision |
|---|---:|---|
| Exact duplicate order rows | 0 | removal rule applies if any appear (see §3) |
| Repeated `order_id` with different content | 0 | run stops if any appear |
| Exact duplicate item rows | 0 | removal rule applies if any appear |
| Repeated (`order_id`, `order_item_id`) with different content | 0 | run stops if any appear |
| Timestamp parse failures (5 date columns) | 0 | non-empty values that cannot be parsed would become empty and are counted |
| Price parse failures | 0 | counted, coerced to empty |
| Freight parse failures | 0 | counted, coerced to empty |
| Null `order_approved_at` | 160 | kept as empty |
| Null `order_delivered_carrier_date` | 1,783 | kept as empty |
| Null `order_delivered_customer_date` | 2,965 | kept as empty; not filled |
| Items with null price or freight | 0 | kept as empty if they occur |
| Orders with no customer row | 0 | kept, `customer_state` empty, counted |
| Products with no category name | 610 | category set to `unknown` |
| Products whose category has no translation | 13 products (2 categories: `pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`) | category set to `unknown` |
| Items whose product is not in the products file | 0 | category set to `unknown`, dimensions left empty, counted |
| Null product dimension values (weight, length, height, width) | 2 products; 18 item rows | kept as empty |

## 3. Cleaning and flagging decisions

1. **Order grain is kept.** One row per order. No order is removed.
2. **Item grain is kept.** One row per item. No item is removed. Items are not
   aggregated before any join. Item rows are joined to products only
   (many-to-one), never to geolocation or payments.
3. **Duplicates.** Exact duplicate rows are removed (first copy kept) and the
   number removed is written to the report. A repeated key with different
   content cannot be resolved safely, so the run stops with an error. Neither
   case occurred in the local run.
4. **Date parsing.** `pd.to_datetime(..., format="%Y-%m-%d %H:%M:%S", errors="coerce")`.
   Non-empty values that fail to parse become empty and are counted per column.
   Date-only columns are derived from the timestamps by taking the calendar date.
5. **Flags** (`row_quality_flags` in `orders_clean.csv`, semicolon-separated, empty when none apply):
   - `delivered_missing_date`: status is `delivered` but no customer delivery date. Observed rows: 8.
   - `carrier_before_purchase`: carrier date earlier than purchase timestamp. Observed rows: 166.
   - `customer_before_carrier`: customer delivery date earlier than carrier date. Observed rows: 23.
   Flagged rows are kept, not excluded.
6. **Customer join.** Left join to customers on `customer_id` (one-to-one). `customer_id`
   is used, not `customer_unique_id`. A missing customer row keeps the order and leaves
   `customer_state` empty.
7. **Category.** English category from the translation table. Missing category
   or missing translation is filled with `unknown`. Observed `unknown` item rows: 1,627.
8. **Missingness flag.** The contract requires `unknown` as the category value for a missing
   or unmatched category. No extra column was added to `order_items_clean.csv`, because Shared
   Contracts v1 fixes the column list. The missing-category case is counted in
   `cleaning_report.json` (`items_unmatched_product`, `items_unknown_category`,
   `products_missing_category`). Flagging by column would need a contract change.
9. **Geolocation.** Not used. There is no ZIP-prefix join.
10. **Payments.** Not used. No payment joins.
11. **Delivery-delay KPI.** Not computed here. `delay_rate_calendar` belongs to Hamza's
    SQL KPI set. This workstream does not publish a competing value.

## 4. Row counts before and after

| Table | Input rows | Exact duplicates removed | Output rows |
|---|---:|---:|---:|
| `orders_clean.csv` | 99,441 | 0 | 99,441 |
| `order_items_clean.csv` | 112,650 | 0 | 112,650 |

No rows were excluded. Exclusion reasons in this run: none.

## 5. Timezone limitation

The source timestamps have no declared timezone. They are parsed as
source-naive values and no conversion is applied. Calendar dates are taken
from the naive timestamps. Results are as accurate as the source allows, but
any timezone-sensitive comparison (for example, a delivery on the calendar day
after purchase across a timezone boundary) cannot be verified from this data.

## 6. Optional product dimension columns

`product_weight_g`, `product_length_cm`, `product_height_cm`, and `product_width_cm`
are included in `order_items_clean.csv` after the seven contract columns. Shared
Contracts v1 lists them as optional dimensions with nulls preserved. Nulls
(18 item rows) are kept, not filled with zero. Zero is not a valid value for
these dimensions.

## 7. Synthetic test coverage

`tests/data/test_clean_eda.py` uses only invented IDs and values. It covers:

- orders grain, column order, and customer state
- flags and date-only columns
- unknown category for missing and untranslated categories
- item grain, multi-item order, and money totals
- deterministic output (same input, same output)
- unknown order for an item (run stops)
- malformed timestamp coerced and counted
- invalid price and freight coerced and counted
- exact duplicate order row removed and counted
- repeated order key with different content (run stops)
- purchase and delivery on the same calendar date
- item with a product missing from the products file (`unknown`, no crash)
- null price and freight preserved (no row dropped)
- order with no customer row kept and counted

## 8. Reproduce

```bash
.venv/bin/python -m pytest -q tests/data/test_clean_eda.py
.venv/bin/python src/data/clean_eda.py
```

Outputs (ignored by git): `data/processed/orders_clean.csv`,
`data/processed/order_items_clean.csv`, `data/processed/cleaning_report.json`.
