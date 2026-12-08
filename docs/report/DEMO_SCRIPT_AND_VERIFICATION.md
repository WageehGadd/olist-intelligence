# Demo script and verification record

Companion to the [final project report](FINAL_PROJECT_REPORT.md).

## Part 1. Live demo walkthrough

About 12 minutes. Run it on the machine that already holds the data and models; setup on other machines has not been verified.

### Before the audience arrives

Connect to the internet: styling and charts come from public CDNs.

> **Warning: do not run `train_classical` on its own.** It rewrites files whose checksums are frozen in the model selection, and the prediction page then shows "model unavailable". The demo needs **no training command at all**. If it has already been run, follow [Rebuilding the delivery model](../app/README.md#rebuilding-the-delivery-model): remove `data/processed/v3_09_mlp_metrics.json`, `data/processed/v3_09_model_selection.json` and `models/local/v3_09_mlp/`, then run `train_classical` and `train_mlp`.

Start the app from the repository root and open <http://127.0.0.1:8000>:

```bash
.venv/bin/python -m uvicorn src.app.main:app
```

### Speakers

| Step | Page | Speaker | Minutes |
|---|---|---|---|
| 1 | `/` | Hamza | 2 |
| 2 | `/sales` | Hasnaa | 2 |
| 3 | `/delivery` | Wageeh | 2.5 |
| 4 | `/predict`, delivery form | Wageeh | 2.5 |
| 5 | `/predict`, review analyzer | Rana | 2 |
| 6 | Close | Wageeh | 1 |

### Step 1. Overview `/` (Hamza)

Show the eight KPI cards and the two charts.

| Card | Expected |
|---|---|
| Total Orders | 99,441 |
| Unique Customers | 96,096 |
| Delivered Orders | 96,478 |
| Delivered Item Value | 13,221,498.11 BRL |
| Delivered Freight Charged | 2,198,275.64 BRL |
| Delivered Item Value + Freight | 15,419,773.75 BRL |
| Late Orders (Eligible) | 6,534 |
| Delay Rate (Calendar) | 6.8% (6,534 of 96,470) |

Say: the numbers come from SQL over SQLite. Items and payments are never joined together; doing so would overstate item value by about BRL 592,000 (4.5%). Item value is not revenue or profit.

**Handoff:** "Hasnaa will show what is being sold."

### Step 2. Sales `/sales` (Hasnaa)

1. With **All periods**, show *Item Value by Product Category*: `health beauty` leads.
2. Set **Period** to `2017-11`: `watches gifts` leads.
3. Return to **All periods**.
4. Scroll to *Item Counts by Category* (`bed_bath_table`, 10,953 delivered items) and *Item Price Distribution* (about 64% of items under BRL 100).

Say: the cleaning step removed no rows; unknown categories are labelled `unknown`. The selector changes only the value chart, and the badge at the top does not change.

**Handoff:** "Wageeh will show whether orders arrived on time."

### Step 3. Delivery `/delivery` (Wageeh)

1. Show the three cards: 96,478 delivered, 6.8% delay rate, 6,534 late.
2. On *Monthly Delivery Delay Rate*, hover over `2018-03`: 19.0% (1,328 of 7,003), the highest among full months. The 100% point in 2016-09 is a single order.
3. Scroll to *Delivery Promise Calibrator* and read these rows:

| State | Current mean promise | 80% | 90% | 95% |
|---|---|---|---|---|
| SP | 19.78 | 12 days | 16 days | 20 days |
| RJ | 27 | 21 days | 29 days | 38 days |
| RR | 46.63 | Insufficient sample | Insufficient sample | Insufficient sample |

Say: this describes past deliveries. It is not a prediction, and it does not show that Olist should change a promise.

### Step 4. Delivery prediction `/predict` (Wageeh)

Say first: "This is a retrospective experiment, and it is weak: on later data only 6.6% of the orders it flagged were late."

Order A, expected **Predicted on time, 2.14%**:

| Field | Value |
|---|---|
| Purchase Date and Time | 2018-05-10 12:30 |
| Estimated Delivery Date | 2018-06-01 |
| Customer State (UF) | SP |
| Item 1: price / freight | 29.90 / 10.20 |

Order B, expected **Predicted late, 10.32%**. Click **Add Item** for the second item:

| Field | Value |
|---|---|
| Purchase Date and Time | 2018-05-10 12:30 |
| Estimated Delivery Date | 2018-05-20 |
| Customer State (UF) | RJ |
| Item 1: price / freight | 120 / 25 |
| Item 2: price / freight | 80 / 18 |

Invalid input: change Order B's estimated date to `2018-05-01` and submit. Expected: "Estimated delivery date cannot be earlier than the purchase date."

These inputs are made up for the demo; they are not dataset orders and have no true outcome.

If asked why 10% counts as "late": the threshold is 3.6%, chosen on validation data. For example, Order A with an estimated date of `2018-05-17` reads "Predicted late" at 3.71%.

**Handoff:** "Rana will show a separate, optional tool for review text."

### Step 5. Review analyzer, same page (Rana)

The sentences are invented; none is a customer review. Paste each one and click **Analyze Review**.

| # | Review text | Meaning | Expected |
|---|---|---|---|
| 1 | `O produto chegou antes do prazo, muito bem embalado. Adorei, recomendo!` | Arrived early, well packed, loved it | Positive (99.9%); complaint not detected |
| 2 | `Ainda não recebi meu pedido e o prazo já venceu. Péssimo atendimento.` | Not received, deadline passed, awful service | Negative (97.8%); complaint detected |
| 3 | `O produto não chegou atrasado, tudo certo.` | It did **not** arrive late, all fine | Positive (72.6%); complaint **detected, which is wrong** |

Say after sentence 3: the model misreads negated delays, because only 30 of its 28,381 training reviews contain one. The highlighted words are where it put weight, not an explanation. Its result never enters the delivery model.

### Step 6. Close (Wageeh)

Say: analytics are reconciled with the raw data; the prediction model is weak and the review tool is an optional extension with weak labels. Nothing is a production service.

### Optional: show the unavailable state

This starts a second copy that has no data or models, without touching the working files. Run from the repository root:

```bash
REPO="$PWD" && git clone . ../olist-empty && cd ../olist-empty && "$REPO/.venv/bin/python" -m uvicorn src.app.main:app --port 8001
```

Open <http://127.0.0.1:8001>. Pages load and say that data is unavailable; submitting a prediction reports that the model is unavailable. Delete the `olist-empty` folder afterwards.

### Backup plan

If the network or the machine fails, present the figures from the [report](FINAL_PROJECT_REPORT.md#8-verified-metrics). Take screenshots of the four pages during rehearsal.

## Part 2. Verification record

Run on 2026-12-08 against the code at commit `e660811` (the commit adding this record changes documentation only). macOS, Python 3.10.20.

### Test suite

```bash
.venv/bin/python -m pytest
```

Result: **468 passed, 1 warning** (a deprecation notice from Starlette's test client).

A fresh clone without data or models, using the same environment: **466 passed, 2 failed**. Both failures are `tests/audit` tests that need `data/processed/t00/`, produced by `.venv/bin/python -B scripts/audit/run.py`. Its pages returned 200; analytics returned 503 `DATA_UNAVAILABLE`; prediction and review analysis returned 503 `MODEL_UNAVAILABLE`.

### End-to-end reconciliation

Values were recomputed from the raw CSVs and compared with the producer files, every API response for all 26 period values, the rendered pages and the model artifacts.

| Group | Checks |
|---|---|
| Producer CSVs against raw data (KPIs, categories, EDA, calibrator) | 1,743 |
| Delay labels and category sums against KPIs | 52 |
| API responses | 448 |
| Rendered pages (Overview, Sales, Delivery) | 119 |
| Prediction API against the model artifact (300 historical orders) | 300 |
| Review API against direct inference (4 invented sentences) | 4 |
| **Total** | **2,666, with 0 mismatches** |

Rerun it from the repository root, after the [build steps](../app/README.md#run-from-raw-data):

```bash
.venv/bin/python scripts/verify_reconciliation.py
```

It only reads files, starts no server and takes a few seconds. It ends with `TOTAL 2666 FAILURES 0`. It exits with 1 on a mismatch and 2 if the data or delivery model is not ready. Without the optional review model it skips 4 checks and ends with 2,662. The counts belong to this dataset.

The table was first produced during V3-14 by a temporary script. [`scripts/verify_reconciliation.py`](../../scripts/verify_reconciliation.py) is the repository version of those checks; its run on 2026-12-08 gave the same count in every group.

### Raw-data rebuild

During V3-14, a clean export plus the nine raw files was rebuilt with the [run guide](../app/README.md#from-scratch-rebuild) commands: data files were byte-identical and both models reproduced. Packages were assembled from the local environment, not downloaded again from PyPI.

### Demo inputs

Orders A and B, the invalid date and the three review sentences were exercised in the browser, with no console errors; the Sales selector and the calibrator rows were checked there too.

### Repository scan

No file under `data/`, `models/` or `.venv/` is tracked. The only tracked CSV files are the two planning task ledgers.

## Part 3. Rehearsal checklist

The live team rehearsal **has not been held**. Complete this before presentation day.

- [ ] Demo machine chosen, charged, and its screen or projector tested
- [ ] Internet checked in the presentation room
- [ ] App starts and `/` shows 99,441 orders
- [ ] No training command has been run since this record
- [ ] Order A and Order B give the expected results
- [ ] Review sentences 1 to 3 give the expected results
- [ ] Each speaker has run their own step once, aloud, with the handoff line
- [ ] Full run timed (about 12 minutes)
- [ ] Everyone can answer: "How good is the delay model?"
- [ ] Everyone can answer: "Is item value revenue?"
- [ ] Screenshots of all four pages saved as backup
- [ ] Instructor confirmation of the V3 scope and the V3-16 extension requested
- [ ] Optional: human spot-check of the review complaint labels

Rehearsal date: ______  Present: ______  Issues found: ______
