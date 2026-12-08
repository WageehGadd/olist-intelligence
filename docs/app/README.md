# Olist Intelligence application: run and integration guide

One FastAPI application serves four server-rendered pages and a JSON API over locally generated files. Integration (V3-14) was verified on 2026-12-08; the results and the open items are recorded below.

## Run from raw data

Requirements: Python 3.10 (verified with 3.10.20) and the nine Olist CSV files, with their original names, in `data/raw/`. The dataset is acquired separately from [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). Run every command from the repository root.

```sh
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements-app.txt -r scripts/audit/requirements.txt
```

Build the analytics files, in this order:

```sh
.venv/bin/python -m src.data.clean_eda
.venv/bin/python -m src.data.eda
.venv/bin/python -m src.sql.load_sqlite
.venv/bin/python -m src.sql.business_kpis
.venv/bin/python -m src.analytics.promise_calibration
```

Build the delivery model, in this order:

```sh
.venv/bin/python -m src.ml.build_delivery_population
.venv/bin/python -m src.ml.features
.venv/bin/python -m src.ml.split
.venv/bin/python -m src.ml.train_classical
.venv/bin/python -m src.ml.train_mlp
```

Optional review analyzer (V3-16). Without it the rest of the app works and `POST /api/v1/analyze-review` returns 503:

```sh
.venv/bin/python -m pip install -r requirements-nlp.txt
.venv/bin/python -m src.ml.train_nlp_reviews
```

Start the app and open <http://127.0.0.1:8000>:

```sh
.venv/bin/python -m uvicorn src.app.main:app
```

All outputs go to `data/processed/`, `data/local/` and `models/local/`, which Git ignores.

### Rebuilding the delivery model

The model steps are meant to run once per checkout. The selection manifest pins the checksums of the V3-08 and V3-09 outputs, so:

- running `train_classical` again makes `POST /api/v1/predict` return 503 `MODEL_UNAVAILABLE`;
- `train_mlp` refuses to overwrite its earlier outputs.

To rebuild on purpose, remove `data/processed/v3_09_mlp_metrics.json`, `data/processed/v3_09_model_selection.json` and `models/local/v3_09_mlp/`, then run `train_classical` and `train_mlp`. Do this only if you mean to replace the frozen selection. Setup never needs `train_mlp --evaluate-test-once`: the one-time test result is already recorded in [model comparison](../ml/model_comparison.md).

## Tests

```sh
.venv/bin/python -m pytest
```

With the data built and PyTorch installed: **468 passed**. Without them:

| Missing | Effect |
|---|---|
| `data/processed/t00/` (fresh clone) | 2 tests in `tests/audit` fail until `.venv/bin/python -B scripts/audit/run.py` has been run |
| PyTorch | the NLP model tests are skipped |
| Node.js | the 3 chart period-selector tests are skipped |

## Routes

| Route | Source |
|---|---|
| `GET /`, `/sales`, `/delivery`, `/predict` | server-rendered pages |
| `GET /health` | `{"status":"ok"}`; says nothing about model readiness |
| `GET /api/v1/analytics/summary?period=` | `sql_kpis.csv` |
| `GET /api/v1/analytics/delivery-monthly?period=` | `sql_kpis.csv`, delay-rate rows |
| `GET /api/v1/analytics/category-item-value?period=` | `sql_category_item_value.csv` |
| `GET /api/v1/analytics/promise-calibration?target=` | `promise_calibration.csv`; `target` is 0.80, 0.90 or 0.95 |
| `GET /api/v1/charts/category-item-counts` | `eda_category_item_counts.csv` |
| `GET /api/v1/charts/item-price-distribution` | `eda_item_price_distribution.csv` |
| `POST /api/v1/predict` | selected delivery model |
| `POST /api/v1/analyze-review` | local review model (optional) |

`period` is `all` or a real `YYYY-MM` month; other values return 422 `INVALID_PERIOD`. For `category-item-value`, `all` returns every period, including the `all` rows; the Sales page keeps only the selected one. OpenAPI documentation is at `/docs`. The full contracts are in [Shared Contracts](../planning/v3/SHARED_CONTRACTS.md).

### Missing or invalid data

A missing source file gives 503 `DATA_UNAVAILABLE` from its API route. Pages stay HTTP 200 and show an unavailable state. A malformed or contract-breaking file gives 500 `DATA_INVALID` without internal paths. A missing or checksum-mismatched model gives 503 `MODEL_UNAVAILABLE`. No fixture or synthetic value is ever substituted.

## Delivery prediction

`POST /api/v1/predict` accepts only `purchase_timestamp` (`YYYY-MM-DDTHH:MM:SS`, no timezone), `estimated_delivery_date` (`YYYY-MM-DD`, not before the purchase date), `customer_state` (Brazilian UF) and a non-empty `items` array of `price` and `freight_value`. Anything else returns 422 `INVALID_INPUT`. The request passes through the same `src/ml/features.py::derive_model_features` used to build the training rows. The response holds `prediction`, `probability_late`, `model_version` (SHA-256 of the artifact) and an academic-use `notice`.

Synthetic example, not a measured result:

```json
{
  "purchase_timestamp": "2018-05-10T12:30:00",
  "estimated_delivery_date": "2018-06-01",
  "customer_state": "SP",
  "items": [{"price": 29.90, "freight_value": 10.20}]
}
```

## Templates

Pages use `templates/pages/{overview,sales,delivery,predict}.html` and `static/`. The neutral templates in `src/app/templates/backend_fallback/` are used only if a page template is missing. Templates and browser code never read data files.

## V3-14 verification record (2026-12-08)

### From-scratch rebuild

A clean export of the repository plus the nine raw files was built with the commands above, in an environment holding only the declared requirements and their dependencies (assembled from locally installed packages; nothing was re-downloaded from PyPI).

- The analytics CSVs, delivery population, features and splits were byte-identical to the working copy.
- The delivery model artifact had the same SHA-256. The metric files differed only in run times, timestamps, the hashes derived from them, and the last digit of one Random Forest threshold.
- The review model retrained to the same `model_version` and identical metrics.
- 468 tests passed.

### Reconciliation

Values were recomputed independently from the raw CSVs, then compared with the producer CSVs, every API response (all 26 period values) and the rendered pages. **2,666 checks, 0 mismatches**, on both the working copy and the rebuild.

To rerun these checks on your own build:

```sh
.venv/bin/python scripts/verify_reconciliation.py
```

It only reads files and exits non-zero on a mismatch or a missing build output. The [verification record](../report/DEMO_SCRIPT_AND_VERIFICATION.md#end-to-end-reconciliation) explains the result.

| Page | Reconciled against | All-period values |
|---|---|---|
| `/` | `sql_kpis.csv` | 99,441 orders; 96,096 unique customers; 96,478 delivered; item value BRL 13,221,498.11; freight BRL 2,198,275.64; total BRL 15,419,773.75 |
| `/sales` | `sql_category_item_value.csv`, `eda_*.csv` | category values sum to the item-value KPI in every period; 72 categories; 6 price bins |
| `/delivery` | `sql_kpis.csv`, `promise_calibration.csv` | delay rate 6.8% (6,534 late of 96,470 eligible); 25 months; 27 states in the promise table |
| `/predict` | local model artifacts | 300 historical orders: API probability and label equal the fitted pipeline's output on the training feature rows; review API equals direct inference on 4 invented sentences |

The delay numerator and denominator also match the independent V3-06 labels in every period. Unit and population strings in `sql_kpis.csv` agree with the definitions in Shared Contracts §4. The service enforces them only for the delay rate, because the contract does not fix the other literal strings.

### Browser check

All four pages were exercised on desktop and at 375 px width: charts drawn, period selectors, delivery prediction form and review analyzer.

### Defects found and fixed

1. **Missing runtime dependencies.** `requirements-app.txt` omitted pandas, NumPy, scikit-learn and joblib, so a fresh install could not import the app. All four are now pinned.
2. **Sales period selector.** Returning to "All periods" after choosing a month showed "No plottable data". `static/js/charts.js` now draws only the rows of the selected period. Covered by `tests/ui/test_chart_period_selector.py`.

## Open items

Delivery model:

- **Weak on later data.** On the held-out test period, precision was 0.066 and recall 0.710 at the frozen threshold of 0.036, and 48% of orders were labelled late although 4.4% were. Average precision was 0.079 and ROC-AUC 0.672. Present it as an academic experiment, not a usable alert. The `/predict` page does not show these figures.
- Probability calibration has not been established.

Review analyzer (V3-16, optional):

- Instructor confirmation of this extension is not recorded (Master Plan §16 item 7).
- No human spot-check of the complaint labels has been done; the 200-review audit was AI-assisted. A reviewer can use `models/local/nlp_reviews/label_audit_seed2026.csv`, which exists only on the machine where the audit ran and is not rebuilt by training.
- Negated delays ("nunca atrasou") are often flagged as complaints: only 30 of 28,381 training reviews negate a delay word.
- Neutral sentiment is weak (F1 0.19). See the [model card](../ml/nlp_review_model.md).

Application and presentation:

- Bootstrap and Plotly load from public CDNs. Without internet the pages lose styling and charts.
- The "Selected period" badge on `/sales` and `/delivery` does not follow the period selector, and the delivery KPI cards always show all periods.
- Sales has no sales-over-time chart; time is explored through the period selector.
- The monthly delay chart includes very small months (September 2016: 1 late of 1 order, shown as 100%), which stretches the axis.

Project:

- The V3-15 [report](../report/FINAL_PROJECT_REPORT.md) and [demo script](../report/DEMO_SCRIPT_AND_VERIFICATION.md) are written; the live team rehearsal has not been held.
- Written evidence of instructor approval for the V3 scope has not been supplied (Master Plan §16 item 1).
- Setup on teammates' machines has not been verified.
