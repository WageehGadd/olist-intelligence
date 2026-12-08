# Olist Intelligence: final project report

Team: Wageeh (lead), Hamza, Hasnaa, Rana. Report date: 2026-12-08.

## 1. Executive summary

Olist Intelligence is an academic analytics application built on the historical Brazilian E-Commerce Public Dataset by Olist (orders from 2016 to 2018). One FastAPI application serves four pages: Overview, Sales, Delivery and Prediction.

- **Business analytics.** 99,441 orders, BRL 13,221,498.11 of delivered item value, and a 6.8% calendar delay rate (6,534 of 96,470 eligible delivered orders). Every figure on the pages reconciles with the raw files.
- **Delivery-delay model.** Logistic Regression was selected over Random Forest and a small neural network. **It is weak on later data:** precision 6.6% at a 4.4% base rate, with 48% of orders flagged. It demonstrates a method; it is not a usable alert.
- **Promise calibration.** A descriptive table of how many days would have covered 80%, 90% or 95% of past deliveries in each state.
- **Review analyzer (optional extension).** A Portuguese Bi-LSTM with attention. Sentiment macro-F1 0.64; the complaint score mostly reproduces the text rules it was trained on.

Nothing here is a production service, a causal claim or a business-impact claim.

## 2. Problem framing

| Question | Where it is answered | Kind of answer |
|---|---|---|
| How much was ordered and delivered, and in which categories? | Overview, Sales | Descriptive |
| How often did delivery miss the promised date, and when? | Overview, Delivery | Descriptive |
| How long a promise would have covered most past deliveries in a state? | Delivery | Descriptive |
| Can lateness be estimated from what is known at purchase? | Prediction | Retrospective experiment |
| Does a review's text complain about delivery? | Prediction | Optional extension |

**Delivery label.** An order is late when its delivery calendar date is strictly after the estimated calendar date. Same-day delivery is on time.

**Population.** Delivered orders with valid purchase, estimate and delivery dates, and neither date before purchase. From 99,441 source orders, 2,963 are not delivered and 8 delivered orders have no delivery date, leaving 96,470. Cancelled and unfinished orders are excluded, not counted as on time. See [target definition](../ml/target_definition.md).

## 3. Data and SQL methodology

Raw CSV files stay local. Each producer reads them and writes ignored files under `data/processed/`; the application only reads those files.

- **Cleaning (Hasnaa).** Order and item grain are kept; no row was removed. Missing or untranslated categories become `unknown`. See [data quality](../eda/data_quality.md).
- **SQLite (Hamza).** Seven tables with declared keys and foreign keys; the load fails on a violation. See [schema](../sql_schema.md).

### Anti-inflation rule

An order can have several items and several payments. Joining both child tables on `order_id` multiplies rows and inflates sums. The KPI queries therefore join orders to items only and never join items to payments.

Measured on this dataset, for delivered orders:

| Query | Rows | Item value (BRL) | Freight (BRL) |
|---|---|---|---|
| Orders joined to items | 110,197 | 13,221,498.11 | 2,198,275.64 |
| Same, also joined to payments | 115,035 | 13,813,828.71 | 2,300,190.35 |
| Inflation from the extra join | +4,838 | +592,330.60 (+4.5%) | +101,914.71 (+4.6%) |

Item value is the sum of item prices. It is not revenue, net revenue or profit. Hamza's SQL outputs are the only source of dashboard KPIs.

### Exploratory findings (Hasnaa)

- `bed_bath_table` has the most delivered items (10,953); the top 10 categories hold about 64% of them.
- About 64% of items cost less than BRL 100.
- November 2017 has the most orders (7,544). The first and last months of the data are incomplete.

See [EDA findings](../eda/findings.md).

## 4. Delivery-delay model

### Leakage controls

- **Eight predictors only:** purchase hour, weekday and month; promised lead days; customer state; item price total; freight total; item count.
- **Excluded:** delivery date, order status, reviews, payments, identifiers and any later aggregate.
- **One shared function**, `derive_model_features`, builds both the training rows and the API request, so training and serving cannot drift apart.
- **Chronological split:** train 2017; validation January to March 2018; test April to August 2018. Imputers, scaler and encoder are fitted on training rows only.
- **Selection before testing:** model and threshold were frozen on validation, then the test period was evaluated once. A later review found that the one-time guard could be bypassed by a caller; it was fixed and the test was not rerun. The fix cannot prove how often the earlier code ran.

These controls keep outcome information out of the predictors. **They do not prove the model has zero leakage:** the extract has no history for the estimated date, the cart amounts or the customer state, so their availability at purchase is assumed. See [feature availability](../ml/feature_availability.md).

### Selection and results

| Candidate | Validation average precision | Validation ROC-AUC |
|---|---|---|
| Dummy (class prior) | 0.129 | 0.500 |
| **Logistic Regression (selected)** | **0.271** | **0.706** |
| Random Forest | 0.200 | 0.625 |
| Small MLP (scikit-learn) | 0.162 | 0.545 |

Held-out test, 32,150 orders, threshold 0.036:

| Predicted on time | Predicted late | |
|---|---|---|
| 16,373 | 14,356 | actually on time (30,729) |
| 412 | 1,009 | actually late (1,421) |

| Measure | Value | Context |
|---|---|---|
| Prevalence | 4.4% | share actually late |
| Precision | 6.6% | 1.5 times the base rate |
| Recall | 71.0% | |
| F1 | 0.120 | |
| Flagged as late | 47.8% | validation: 18.2% at the same threshold |
| Average precision | 0.079 | no-skill level is 0.044 |
| ROC-AUC | 0.672 | |
| Accuracy | 54.1% | always answering "on time" would score 95.6% |

Flagged orders were late 6.6% of the time and unflagged orders 2.5%, so the ranking carries a weak signal. See [model comparison](../ml/model_comparison.md).

### Why it is weak

These are likely contributors. No experiment here separates or measures them.

- **Rare, shifting target.** Late orders were 5.6% of training, 12.9% of validation and 4.4% of test.
- **Threshold chosen on a different period.** 0.036 maximised F1 on validation, where lateness was much more common. It is below the training base rate, and on test it flags almost half the orders.
- **Little information at purchase time.** The eight predictors say nothing about seller handling, carrier, distance or later events.

## 5. Delivery Promise Calibrator (V3-17)

For each state and target, the smallest whole number of days from purchase to delivery that covered at least that share of past eligible orders. States with fewer than 200 orders are shown as insufficient sample (AC, AM, AP, RR). The build stops unless its population equals the delay-rate denominator.

| State | Eligible orders | Current mean promise (days) | 80% | 90% | 95% |
|---|---|---|---|---|---|
| SP | 40,494 | 19.8 | 12 | 16 | 20 |
| RJ | 12,350 | 27.0 | 21 | 29 | 38 |
| AL | 397 | 33.2 | 33 | 40 | 46 |

Across the 23 states with enough orders, the 90% figure ranges from 16 to 40 days.

It is a **description of the past**. The shares are measured on the same orders used to pick the days and were not tested on later data. A single number per state is not directly comparable with an average of per-order promises. It does not show that changing a promise would change delivery or customer behaviour, and it is never a model input.

## 6. Review analyzer (V3-16, optional)

Embedding, bidirectional LSTM and attention, with one head for sentiment and one for delivery complaint. Trained on 40,551 real Portuguese reviews, split by `order_id` (28,381 train, 6,084 validation, 6,086 test). No synthetic sentences were used for training.

**Both targets are weak labels:** sentiment comes from the star score and the complaint label from text rules.

| Test metric | Value |
|---|---|
| Sentiment macro-F1 | 0.636 |
| F1 negative / neutral / positive | 0.80 / 0.19 / 0.91 |
| Complaint precision / recall / F1 | 0.970 / 0.960 / 0.965 |
| Complaint average precision / ROC-AUC | 0.988 / 0.996 |

The complaint figures measure **agreement with the rules**, not real-world accuracy. A 200-review audit of the rules, done by an AI assistant and not by a person, estimated 93% precision and about 80% recall. See the [model card](../ml/nlp_review_model.md).

Review results never reach the delivery features, the delivery model or `POST /api/v1/predict`.

## 7. Application

FastAPI, Jinja2, Bootstrap and Plotly. Missing data gives an explicit unavailable state (`DATA_UNAVAILABLE`, `MODEL_UNAVAILABLE`); no sample value is ever substituted. Routes and run steps are in the [run guide](../app/README.md).

## 8. Verified metrics

| Component | Metric | Value | Source |
|---|---|---|---|
| SQL | Orders | 99,441 | `sql_kpis.csv` |
| SQL | Unique customers | 96,096 | `sql_kpis.csv` |
| SQL | Delivered orders | 96,478 | `sql_kpis.csv` |
| SQL | Delivered item value | BRL 13,221,498.11 | `sql_kpis.csv` |
| SQL | Freight charged | BRL 2,198,275.64 | `sql_kpis.csv` |
| SQL | Item value plus freight | BRL 15,419,773.75 | `sql_kpis.csv` |
| SQL | Delay rate | 6.77% (6,534 / 96,470) | `sql_kpis.csv` |
| SQL | Category rows | 72 categories; sum equals item value | `sql_category_item_value.csv` |
| Delivery model | Validation average precision | 0.271 | `v3_09_model_selection.json` |
| Delivery model | Test precision / recall / F1 | 0.066 / 0.710 / 0.120 | `v3_09_final_test_metrics.json` |
| Delivery model | Test average precision / ROC-AUC | 0.079 / 0.672 | `v3_09_final_test_metrics.json` |
| Calibrator | Rows | 81 (69 with a value, 12 insufficient) | `promise_calibration.csv` |
| Review model | Sentiment macro-F1 | 0.636 | `nlp_review_model.md`, `metadata.json` |
| Review model | Complaint F1 | 0.965 (against rules) | `nlp_review_model.md`, `metadata.json` |

Verification on 2026-12-08: 468 tests passed and 2,666 reconciliation checks had no mismatch. Details are in the [demo script and verification record](DEMO_SCRIPT_AND_VERIFICATION.md#part-2-verification-record).

## 9. Limitations and open items

### Delivery model

- **Low precision (6.6%) and a 48% flag rate** on the test period. Do not use it for decisions.
- Probabilities are not calibrated. A result can read "Predicted late" with a 3.7% probability, because the threshold is 3.6%.
- The label covers delivered orders only, and the data has no extraction date to prove follow-up was complete.
- The `/predict` page shows an academic-use notice but not these test figures.

### Review analyzer

- **Negated delays are often flagged as complaints** (for example "não chegou atrasado"). Only 30 of 28,381 training reviews negate a delay word. The team lead chose to keep training data to real reviews and document this.
- Neutral sentiment is weak (F1 0.19).
- **Instructor confirmation** of this extension is not recorded.
- **Optional human spot-check** of the complaint labels is not done. The audit file `models/local/nlp_reviews/label_audit_seed2026.csv` is local to the machine that ran the audit and is not rebuilt by training.
- Personal-data masking is partial, so model files stay local.

### Application and project

- Styling and charts need internet (public CDNs).
- The "Selected period" badge does not follow the period selector; delivery KPI cards show all periods.
- September 2016 (1 late of 1 order) appears as 100% and stretches the monthly chart.
- Written evidence of instructor approval for the V3 scope has not been supplied.
- Setup on teammates' machines has not been verified.
- The live team rehearsal has not been held.

## 10. Contributions

Based on the repository history and task records.

| Member | Contribution |
|---|---|
| Hamza | Designed and implemented the SQLite warehouse (V3-02) and the anti-inflation KPI queries (V3-03), with review corrections by Wageeh. Wageeh integrated the strict schema reader and API endpoints on top of them |
| Hasnaa | Cleaning script and tests (V3-04); EDA script, tests and findings (V3-05). Wageeh completed the cleaning report and edge cases |
| Rana | UI shell and four pages (V3-10, V3-11); initial review model (V3-16). Wageeh completed period selectors, preview, and the review contract, route, card, tests and model card |
| Wageeh | Scope and contracts (V3-01); delivery population, features, models and selection (V3-06 to V3-09); API and prediction (V3-12, V3-13); integration (V3-14); report and demo script (V3-15); calibrator (V3-17); reviews and merges |
