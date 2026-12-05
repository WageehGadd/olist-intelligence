# EDA Findings (V3-05)

Owner: Hasnaa

These findings describe the data. They do not explain why things happen.
They are not shared KPI values: Hamza publishes the official KPIs.
All numbers come from the cleaned files (`orders_clean.csv`, `order_items_clean.csv`)
and can be recreated with `python src/data/eda.py --data-dir data/processed`.

## 1. Populations used

| Analysis | Population |
|---|---|
| Items in each category | items of delivered orders (110197 items) |
| Price groups | all items with a valid price (112650 items) |
| Orders in each month | all orders (99441 orders) |
| Item value in each month | items of delivered orders, price only (no freight) |
| Items in each order | all orders that have items (98666 orders) |
| Freight value | all items (112650 items) |

All counts are counts of item rows or orders, never money, unless the table says BRL.

## 2. Items in each category

- 110197 of the 112650 items (about 97.8%) belong to delivered orders. Only these items are used here.
- The table has 72 rows: 71 translated categories and "unknown".
- The category with the most items is bed_bath_table (10953 items, about 9.9%), followed by health_beauty (9465), sports_leisure (8431), furniture_decor (8160) and computers_accessories (7644).
- The top 5 categories have about 40.5% of the delivered items, and the top 10 have about 63.7%.
- File: `data/processed/eda_category_item_counts.csv` (not committed).

## 3. Item price distribution

| Price group (BRL) | Items | Share |
|---|---|---|
| 0-25 | 13446 | 11.9% |
| 25-50 | 25578 | 22.7% |
| 50-100 | 33141 | 29.4% |
| 100-250 | 30830 | 27.4% |
| 250-500 | 6416 | 5.7% |
| 500+ | 3239 | 2.9% |

- All 112650 items have a valid price.
- About 64.1% of the items cost less than 100 BRL, and about 91.4% cost less than 250 BRL.
- A price on the lower limit of a group goes in that group (25 goes in 25-50, 500 goes in 500+).
- File: `data/processed/eda_item_price_distribution.csv` (not committed).

## 4. Orders in each month

- Orders grow from 800 in January 2017 to about 4300 in August 2017.
- The highest month is November 2017 (7544 orders). From January to August 2018 there are between 6167 and 7269 orders each month.
- Some months have very few orders: September 2016 (4), December 2016 (1), September 2018 (16) and October 2018 (4). There are no orders in November 2016.
- The data is not complete in these months, so they should not be compared with the other months.

## 5. Item value in each month (delivered orders)

- The item value grows from about 111,800 BRL in January 2017 to about 987,800 BRL in November 2017, the highest month.
- From January to August 2018 it is between about 826,000 and 978,000 BRL each month.
- September and October 2018 are zero, because there are no delivered orders with items in these months.
- This is the sum of item prices only. It is not revenue or profit.

## 6. Items in each order

- About 90.1% of the orders have 1 item and about 97.7% have 1 or 2 items.
- 256 orders (about 0.26%) have 6 items or more. The largest order has 21 items.
- The items file has no quantity column, so two units of the same product are two rows.
- Orders with many items were kept, because there is no evidence that they are errors.

## 7. Freight value

- The median freight is 16.26 BRL, the mean is 19.99 BRL and the highest value is 409.68 BRL.
- With the IQR method the limits are about 0.975 and 33.255 BRL. 521 items are below the lower limit (383 of them have zero freight) and 11613 are above the upper limit. Together they are 10.77% of the items.
- These values were kept, because there is no evidence that they are errors.

## 8. Limits of this analysis

- The timezone of the dates is not given in the dataset.
- The first and last months of the data are not complete.
- Counts and sums describe the data. They do not show why a value is high or low.
- The item value is not revenue, and item value plus freight is not profit.
- Price and freight outliers can be real. Weight, distance or product type might explain some of them, but this was not checked.
