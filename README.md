# Olist Intelligence

An academic e-commerce analytics and predictive-intelligence demonstration using the historical Brazilian E-Commerce Public Dataset by Olist.

**Official execution baseline: V3.** The baseline was introduced by the transition merge `97f874d974b402b077e57a0361dda485c838adc5`; that is a historical baseline commit, not the current repository HEAD. V2.2 remains preserved as historical project and audit context.

## Start here

- [V3 Team Start Here](docs/planning/TEAM_START_HERE.md)
- [Final project report](docs/report/FINAL_PROJECT_REPORT.md) and [demo script, verification record and rehearsal checklist](docs/report/DEMO_SCRIPT_AND_VERIFICATION.md)
- [V3 Master Execution Plan](docs/planning/v3/MASTER_EXECUTION_PLAN_V3.md)
- [Canonical V3 Task Ledger](docs/planning/v3/OLIST_INTELLIGENCE_TASK_LEDGER_V3.csv)
- [Frozen Shared Contracts v1](docs/planning/v3/SHARED_CONTRACTS.md)
- Individual execution plans: [Wageeh](docs/planning/v3/WAGEEH_EXECUTION_PLAN.md), [Hamza](docs/planning/v3/HAMZA_EXECUTION_PLAN.md), [Hasnaa](docs/planning/v3/HASNAA_EXECUTION_PLAN.md), and [Rana](docs/planning/v3/RANA_EXECUTION_PLAN.md)

## Project scope and status

V3 combines SQLite business KPIs, data cleaning and EDA, a retrospective delivered-order delivery-delay task, and one FastAPI application serving Jinja2/Bootstrap pages. The model work compares Logistic Regression, Random Forest and a small MLP on the same chronological split; Logistic Regression was selected. It does not include React, RFM/customer prediction, or production CI/CD/deployment scope.

| Tasks | Content | Status |
|---|---|---|
| V3-01 | Scope, shared contracts, setup | Completed |
| V3-02, V3-03 | SQLite loading and business KPIs (Hamza) | Completed |
| V3-04, V3-05 | Cleaning and EDA (Hasnaa) | Completed |
| V3-06 to V3-09 | Delivery population, features, models, selection | Completed |
| V3-10, V3-11 | UI shell, four pages, charts, form (Rana) | Completed |
| V3-12, V3-13 | Application, analytics API, prediction endpoint | Completed |
| V3-14 | Integration and end-to-end reconciliation | Done |
| V3-15 | Verification record, report, demo script | Done; live team rehearsal still to be held |
| V3-16 | Optional review sentiment and delay-complaint analyzer (not MVP) | Done, with documented limitations; instructor confirmation not recorded |
| V3-17 | Delivery Promise Calibrator (retrospective planning aid) | Done |

The team leader reports instructor approval of the simplified V3 scope; no written evidence has been supplied and the report is not independently verified here. V3-01 and Shared Contracts v1 are recorded completed/frozen under delegated team-lead approval.

## Architecture

```
data/raw/*.csv (local, ignored)
 ├─ src/data        cleaning and EDA ─────────────┐
 ├─ src/sql         SQLite and business KPIs ─────┤
 ├─ src/analytics   promise calibration ──────────┼─► data/processed/*.csv ─┐
 ├─ src/ml          delivery features and models ─┴─► models/local/ ────────┤
 └─ src/ml (nlp_*)  optional review model ──────────► models/local/ ────────┤
                                                                            ▼
                      src/app (FastAPI): JSON API + Jinja2 pages (templates/, static/)
                      /  ·  /sales  ·  /delivery  ·  /predict
```

The application only reads generated files; it never recalculates KPIs or substitutes sample values. When a file or model is missing it says so. Delivery prediction and review analysis are independent: review text never feeds the delivery model.

## Setup and run

Python 3.10 and the nine Olist CSV files in `data/raw/` are required. After the one-time build steps in the [run guide](docs/app/README.md#run-from-raw-data):

```sh
.venv/bin/python -m uvicorn src.app.main:app
```

Then open <http://127.0.0.1:8000>. A fresh clone has no data or models, so pages show an unavailable state until the build steps have run.

## Tests

```sh
.venv/bin/python -m pytest
```

468 tests pass with the local data built and PyTorch installed. See the [run guide](docs/app/README.md#tests) for what changes without them, and its [open items](docs/app/README.md#open-items) for known limitations.

## Data and scientific limits

The target is retrospective and conditional on eligible delivered orders. Historical snapshots cannot establish complete follow-up or prove every predictor was available at purchase time. The model is not an all-order live risk estimate, performs weakly on the held-out period, and no causal or production-readiness claim is made. Instructor approval provenance, dataset acquisition, and remaining limitations are documented in the V3 plan and kickoff record.

Original datasets, generated outputs, local databases, trained model files, credentials, and local environments remain outside Git. The dataset is acquired separately; this repository does not redistribute it. See the [V3 setup gates](docs/planning/v3/V3-01_CONTRACT_FREEZE_AND_KICKOFF.md) for dataset acquisition.

## Historical V2.2 and audit records

- [Historical V2.2 Master Execution Plan](docs/planning/OLIST_INTELLIGENCE_MASTER_EXECUTION_PLAN_V2_2.md)
- [Historical V2.2 Task Ledger](docs/planning/OLIST_INTELLIGENCE_TASK_LEDGER_V2_2.csv)
- [V2.2-to-V3 transition record](docs/planning/v3/V2_TO_V3_TRANSITION_PLAN.md)
- [T-00 dataset audit](docs/audits/FINAL_DATASET_AUDIT_REPORT.md) and [reproduction guide](docs/audits/README.md)
- [Historical V2.2 Team Start Here archive](docs/planning/archive/TEAM_START_HERE_V2_2.md)
