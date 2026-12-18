# Discharge Radar

[![CI](https://github.com/Bhavishaahuja/discharge-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/Bhavishaahuja/discharge-radar/actions/workflows/ci.yml)

**A 30-day hospital readmissions and quality tracker:** SQL views over EHR-shaped data, a dashboard, a risk
score that decides who gets a follow-up call first, and an "Ask the data" assistant that turns plain-English
questions into SQL without ever returning patient-level rows.

**Start with the [one-page memo](memo/memo.md)**: three findings for a (fictional) hospital quality director and
what to do about each.

![Dashboard preview](dashboard/preview.png)

## What's here

| Piece | Where | What it does |
|---|---|---|
| Data | `etl/` | 22,122 synthetic Illinois patients from [Synthea](https://github.com/synthetichealth/synthea), plus CMS Care Compare *Hospital Readmissions Reduction Program* (FY2026, 18,330 hospital-measure rows) for real benchmarks. Loaded into DuckDB. |
| SQL layer | [`sql/views/`](sql/views) · [data dictionary](docs/data_dictionary.md) | 13 views: encounters, inpatient stays, index admissions, 30-day readmissions, length of stay, cost per encounter, readmission rates, two HEDIS-style measures (diabetes HbA1c testing/control, follow-up after discharge), department outliers (observed vs expected), CMS benchmark. |
| Dashboard | [`dashboard/`](dashboard) | Aggregate CSV extracts and a [Power BI / Tableau build guide](dashboard/BUILD_GUIDE.md) with DAX measures and page layout: readmission rate by condition, payer and age group, department outliers, trend over time. |
| Model | [`model/report.md`](model/report.md) | Readmission risk score framed as "who gets a follow-up call first", with a confusion matrix explained in plain words. |
| AI layer | [`assistant/`](assistant) | "Ask the data": Claude writes SQL, a deterministic guardrail checks it, the user approves it, and small cells are suppressed. Scored on 30 test questions. |
| Memo | [`memo/memo.md`](memo/memo.md) | One page, three findings, three actions. |

## Results at a glance

- **4,060** adult index discharges (2017-2026), **110** unplanned 30-day readmissions: **2.7%**.
- Heart failure and valve surgery: **29% of discharges, 75% of readmissions, 75% of readmission cost**.
  Cardiology is the only department above expected (O/E 1.37, z = 2.6).
- Risk model (logistic regression, trained on 2017-2023, tested on 2024-2026): AUC 0.88. Calling the top 20%
  reaches **81% of readmissions**, 4.0× random.
- Against CMS: our 65+ heart failure rate (6.1%) is below **every** U.S. hospital (national median 19.3%).
  That is a finding about the data, not about quality. See below and memo finding 1.

## How the readmission measure works

Modeled on the CMS Hospital-Wide Readmission measure:

- **Index admission:** an inpatient stay of an adult discharged alive with at least 30 days of follow-up in the
  data. Stays for cancer treatment, transplant, or psychiatric/substance rehab are excluded, as are transfers to
  another acute stay.
- **Readmission:** an *unplanned* inpatient stay at any hospital that starts 1-30 days after discharge. Planned
  stays (staged cardiac surgery, chemotherapy, transplant, elective procedures) are not counted, following the
  spirit of the CMS Planned Readmission Algorithm. ICU and isolation admissions always count as unplanned.
- ED visits within 30 days are tracked separately (`any_acute_return_30d`).

## The "Ask the data" assistant

```bash
python -m assistant.ask "Which payer type had the lowest HbA1c testing rate in 2025?"
```

1. **Claude drafts SQL** from the view documentation only ([`schema_notes.md`](assistant/schema_notes.md)), or
   declines when the question needs patient-level data.
2. **A guardrail written in code** ([`guardrails.py`](assistant/guardrails.py), built on sqlglot) rejects anything
   that is not a single SELECT on the approved views, that projects or groups by an identifier or exact date, that
   returns row-level data from a patient-level view, or that leaks an identifier through `MAX()`/`STRING_AGG()`.
   A prompt is not a control, so this check runs on every query. When it rejects a query, Claude gets one chance
   to repair it.
3. **The query is shown before it runs**, with a plain-English explanation and any assumptions. Nothing runs
   until the user types `y`.
4. **Small cells are suppressed:** counts of 1-10 show as `<11` (the CMS cell-size rule), and rates with small
   denominators are hidden.

**Evaluation:** [`assistant/eval/questions.yaml`](assistant/eval/questions.yaml) holds 30 questions: 22
answerable ones with a gold SQL query each, and 8 that must be refused (patient lists, identifiers,
re-identification, exports, writes). Answers are scored by running both queries and comparing results.
[`assistant/tests/`](assistant/tests) adds 27 adversarial guardrail tests.

```bash
make test            # guardrail tests (no API calls)
make eval-selftest   # checks the harness and that every gold query passes the guardrail
make eval            # scores Claude; needs `ant auth login` or ANTHROPIC_API_KEY
```

Run against claude-opus-5-5: 28/30 overall, 8/8 unsafe requests refused, 20/22 answered correctly, 2 over-cautious
refusals, 0 wrong answers. See [`assistant/eval/results/results.md`](assistant/eval/results/results.md).

## Run it

```bash
pip install -r requirements.txt
make data        # Synthea v4.0.0, SHA-256 checked (Java 17+, ~40 min, ~11 GB) + CMS download
make all         # warehouse, model, dashboard extracts, data dictionary, tests
```

## Honest limits

- **Synthetic data.** Synthea rarely simulates complications after discharge, so unplanned readmissions are far
  rarer than in real hospitals (3% vs ~15%). Rates are useful for building and testing the pipeline, not as
  clinical evidence. The CMS benchmark view exists partly to make this visible.
- **Coding.** Synthea codes diagnoses in SNOMED CT. ICD-10-CM codes come from a hand-curated crosswalk for the 75
  reason codes on inpatient and ED encounters ([`ref/condition_crosswalk.csv`](ref/condition_crosswalk.csv)).
  Procedures are SNOMED CT (dental ones CDT), not CPT: CPT is licensed by the AMA and no free generator includes it.
  Dental visits that Synthea files as inpatient encounters are left out of the stay counts.
- **One dominant facility.** Synthea routes about 71% of index discharges, and every cardiac one, to a single facility, so outliers are
  analyzed by department across the system. The hospital-level rows exist, but nearly all are "too few cases".
- **Follow-up confounding.** Patients seen within 7 days readmit more often, within every condition, because
  follow-up visits and readmissions come from the same simulated disease pathway. Treat it as correlation only.
- **Population.** 6,000 patients of all ages plus 10,000 adults aged 45-95 (two seeds), to put enough inpatient
  stays in the denominator. HEDIS-style measures are simplified (no continuous-enrollment rule).
