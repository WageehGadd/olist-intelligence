# Olist Intelligence V3 — Team Start Here

For Wageeh, Hamza, Hasnaa, and Rana. **V3 is the official execution baseline on `main`.** This guide points to the frozen V3 plan and ledger; it does not authorize a task start by itself.

## What we built

A bounded academic demonstration using the historical Brazilian E-Commerce Public Dataset by Olist: SQLite business analytics, data cleaning and EDA, retrospective delivery-delay prediction, and one FastAPI application serving Jinja2/Bootstrap pages. The ML stream compared Logistic Regression and Random Forest with a small MLP on the same population and chronological evaluation design; Logistic Regression was selected. Two additions were approved later by the team lead: the Delivery Promise Calibrator (V3-17) and an optional Portuguese review analyzer (V3-16, Bi-LSTM with attention, not part of the MVP). The scope does not include React, CNN/BERT review modeling, RFM/customer prediction, or a production CI/CD/deployment platform.

The delivery label is retrospective and limited to eligible delivered orders. The historical extract cannot prove that every feature was available at purchase time, and the result is not a live all-order operational risk estimate. The model is weak on the held-out period. This is an academic demonstration, not a production service or causal/business-impact claim.

## What to do now: rehearse

All V3 tasks are completed. The live team rehearsal has **not** been held.

- Read the [demo script, verification record and rehearsal checklist](../report/DEMO_SCRIPT_AND_VERIFICATION.md): it names each speaker, the exact inputs and the expected results.
- Read the [final project report](../report/FINAL_PROJECT_REPORT.md), especially its limitations.
- To run the app, follow the [run guide](../app/README.md). **Do not run `train_classical` on its own**: prediction stops working until the selection files are rebuilt.

## Official V3 references

- [Master Execution Plan](v3/MASTER_EXECUTION_PLAN_V3.md) — scope, task specifications, dependencies, acceptance criteria, workflow, and limitations.
- [Shared Contracts v1](v3/SHARED_CONTRACTS.md) — canonical frozen data, KPI, file, API, and UI interfaces.
- [Canonical V3 Task Ledger](v3/OLIST_INTELLIGENCE_TASK_LEDGER_V3.csv) — task owner, dependencies, status, and deliverables.
- Individual plans: [Wageeh](v3/WAGEEH_EXECUTION_PLAN.md), [Hamza](v3/HAMZA_EXECUTION_PLAN.md), [Hasnaa](v3/HASNAA_EXECUTION_PLAN.md), and [Rana](v3/RANA_EXECUTION_PLAN.md).
- [V3-01 contract and kickoff record](v3/V3-01_CONTRACT_FREEZE_AND_KICKOFF.md) — approval provenance, agreed workflow, and per-member setup gates.
- [V2.2-to-V3 transition record](v3/V2_TO_V3_TRANSITION_PLAN.md).
- [Historical V2.2 onboarding archive](archive/TEAM_START_HERE_V2_2.md), [V2.2 Master Plan](OLIST_INTELLIGENCE_MASTER_EXECUTION_PLAN_V2_2.md), and [V2.2 Task Ledger](OLIST_INTELLIGENCE_TASK_LEDGER_V2_2.csv).

If this guide and the Master Plan or ledger differ, the Master Plan and canonical V3 ledger govern task scope, ownership, dependencies, and status; Shared Contracts v1 governs interfaces.

## Approval and current ledger status

The team leader reports that the instructor approved the simplified V3 scope. No written approval evidence was supplied, and this report is not independently authenticated here. Instructor confirmation of the optional V3-16 extension is not recorded. V3-01 and Shared Contracts v1 are recorded complete/frozen under delegated team-lead approval. The earlier V2.2 approval record concerns the original concept and is not evidence of V3 instructor approval.

Status on `main` as of 2026-12-08, matching the ledger and the root README:

| Task | Content | Owner | Status |
|---|---|---|---|
| V3-01 | Scope, shared contracts, setup | Wageeh | Completed |
| V3-02, V3-03 | SQLite loading and business KPIs | Hamza | Completed |
| V3-04, V3-05 | Cleaning and EDA | Hasnaa | Completed |
| V3-06 to V3-09 | Delivery population, features, models, selection | Wageeh | Completed |
| V3-10, V3-11 | UI shell, four pages, charts, form | Rana | Completed |
| V3-12, V3-13 | Application, analytics API, prediction endpoint | Wageeh | Completed |
| V3-14 | Integration and end-to-end reconciliation | Wageeh | Done |
| V3-15 | Verification record, report, demo script | Wageeh | Done; live team rehearsal still to be held |
| V3-16 | Optional review analyzer (not MVP) | Rana; Wageeh co-owner | Done, with documented limitations |
| V3-17 | Delivery Promise Calibrator | Wageeh | Done |

Open items outside the task statuses: instructor confirmation, an optional human spot-check of the review complaint labels, verification of teammates' local setups, and the rehearsal. They are listed in the [final report](../report/FINAL_PROJECT_REPORT.md#9-limitations-and-open-items).

## Setting up your own machine

1. In your own checkout, verify the repository identity, update from `main`, and confirm a clean working tree.
2. Verify that all nine Olist CSVs listed in the kickoff record are extracted under `data/raw/`. Keep source data local; do not send record-level samples or commit it.
3. Follow the [run guide](../app/README.md#run-from-raw-data). It needs Python 3.10 and the pinned requirement files.
4. Run `.venv/bin/python -m pytest` and share pass/fail and version information, not private data.

If data, dependencies or a step fail, ask Wageeh.

## Branch and Pull Request workflow

For any further change, use a task-specific branch, make focused changes, run the relevant tests and `git diff --check`, and inspect the staged file list. Open a Pull Request into `main`; do not push directly to `main`. The team lead reviews and explicitly coordinates merges. These are the agreed team workflow, not a claim that GitHub branch protection or CI enforcement is configured. Report blockers before proposing changes to Shared Contracts v1.

Authentic raw CSVs, generated data, SQLite databases, trained model binaries, secrets, virtual environments, and caches stay outside Git. Do not interpret a local test result as GitHub CI.
