# Discharge Radar

A 30-day hospital readmissions and quality tracker built on synthetic EHR data.

> Work in progress. The full write-up, dashboard and evaluation results land as each piece is finished.

- **Data:** [Synthea](https://github.com/synthetichealth/synthea) synthetic patients (Illinois), plus CMS Care Compare
  Hospital Readmissions Reduction Program rates for real-hospital benchmarks.
- **SQL layer:** 13 views in DuckDB (`sql/views/`): encounters, inpatient stays, index admissions, 30-day
  readmissions, length of stay, cost per encounter, HEDIS-style quality measures, department outliers, CMS benchmark.
- **Model:** readmission risk score to prioritize follow-up calls (`model/`).
- **AI layer:** "Ask the data", plain English to SQL with guardrails and a 30-question eval (`assistant/`).
