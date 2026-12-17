# Views available to the assistant (DuckDB, schema `mart`)

Prefer the aggregate views. Use patient-level views only inside COUNT/SUM/AVG/MEDIAN with GROUP BY.

## Aggregate views (safe to select from directly)

- **mart.v_readmission_rates**: 30-day readmission rates in long format.
  One row per (dimension, dimension_value, discharge_year). `discharge_year = 0` means all years combined.
  `dimension` is one of: 'overall' (dimension_value = 'All'), 'condition_group', 'service_line',
  'payer_type', 'age_group', 'sex', 'hospital'. Columns: index_admissions, readmissions,
  readmission_rate_pct (percent), ed_returns, acute_return_rate_pct (readmission OR ED visit, percent),
  avg_index_los_days, avg_index_cost, total_readmission_cost.
- **mart.v_los_summary**: length of stay. Grain: discharge_month x hospital x service_line x condition_group
  x payer_type x age_group. Adult stays discharged alive since 2017, planned or not. Columns: stays,
  total_los_days, avg_los_days, median_los_days, long_stays_7plus, icu_stays, total_cost.
  For an average over several rows use sum(total_los_days) / sum(stays), never avg(avg_los_days).
- **mart.v_quality_measure_summary**: HEDIS-style measures. Columns: measure, direction, measurement_year,
  payer_type ('All' = overall), denominator, numerator, rate_pct. Measures:
  'Diabetes: HbA1c tested', 'Diabetes: HbA1c < 8.0% (controlled)',
  'Diabetes: HbA1c > 9.0% or untested (poor control)', 'Follow-up within 7 days of discharge',
  'Follow-up within 30 days of discharge'.
- **mart.v_department_outliers**: observed vs expected readmissions. level = 'service_line'
  (department across all hospitals, hospital_name = 'All hospitals') or 'hospital_service_line'.
  Columns: index_admissions, observed, expected, observed_rate_pct, expected_rate_pct, oe_ratio, z_score,
  outlier_flag ('Higher than expected', 'Lower than expected', 'As expected', 'Too few cases').
- **mart.v_cms_benchmark**: our rate vs real CMS hospitals by CMS measure (AMI, HF, PN, COPD, CABG, hip/knee).
  Columns: measure_name, measure_label ('Heart failure', 'Heart attack (AMI)', 'Pneumonia', 'COPD',
  'Coronary bypass surgery (CABG)', 'Hip/knee replacement'), our_index_admissions, our_rate_pct,
  our_index_admissions_65plus, our_rate_65plus_pct, cms_national_median_pct, cms_national_p10_pct,
  cms_national_p90_pct, cms_illinois_median_pct, cms_illinois_hospitals, cms_hospitals_reporting,
  gap_vs_national_pts, pct_of_cms_hospitals_below_us.

## Patient-level views (aggregate only)

- **mart.v_readmissions_30d**: one row per index admission (the readmission denominator).
  discharge_month (date, first of month), discharge_year, los_days, age_at_admit, age_group
  ('18-44','45-64','65-74','75-84','85+'), sex ('Male','Female'), payer_type ('Medicare','Medicaid',
  'Dual eligible','Commercial','Uninsured'), payer_name, condition_group, service_line, cms_measure,
  hospital_name, principal_dx_icd10, icu_flag, stay_cost, readmitted_30d (boolean), days_to_readmit,
  readmit_condition_group, readmit_same_condition (boolean), readmit_cost, ed_return_30d (boolean),
  any_acute_return_30d (boolean), died_within_30d (boolean).
  Readmission rate = 100.0 * avg(readmitted_30d::int).
- **mart.v_inpatient_stays**: every inpatient stay (including planned, pediatric, in-hospital deaths).
  los_days, condition_group, service_line, admission_type ('acute','planned_procedure','oncology_treatment',
  'transplant','psych_rehab','obstetric'), is_planned, icu_flag, died_in_hospital, stay_cost, payer_type,
  age_group, discharge_year, discharge_month, hospital_name.
- **mart.v_index_admissions**: every inpatient stay plus `is_index` and `exclusion_reason`
  (why a stay cannot start a readmission window).
- **mart.v_encounters**: every encounter since 2016. encounter_class ('inpatient','emergency','ambulatory',
  'outpatient','wellness','urgentcare','snf','hospice','home','virtual'), age_group, payer_type,
  hospital_name, reason_icd10_code, total_claim_cost, payer_coverage.
- **mart.v_cost_per_encounter**: encounters since 2017 with encounter_class, encounter_year, payer_type,
  age_group, condition_group, total_cost, payer_paid, patient_paid (out of pocket), payer_share.
- **mart.v_hedis_a1c_testing**: one row per diabetic patient-year in the A1c measure denominator.
  measurement_year, age_group, sex, payer_type, a1c_tested, a1c_tests, last_a1c_pct, a1c_controlled_lt8,
  a1c_poor_control_gt9.
- **mart.v_hedis_followup_after_discharge**: one row per index discharge in the follow-up measure.
  discharge_year, service_line, condition_group, payer_type, age_group, readmitted_30d,
  days_to_first_followup, followup_7d, followup_30d.
- **mart.v_patients**: one row per patient: birth_year, sex, race, ethnicity, county, income_band.

Reference: **ref.condition_crosswalk** (snomed_code, icd10_code, condition_group, service_line, admission_type, cms_measure).

## Conventions
- Rates are percentages rounded to 2 decimals. "All years" means discharge_year = 0 in v_readmission_rates.
- Data runs from 2017 to Dec 2026; discharges after Nov 17, 2026 have no complete 30-day window.
- Never select or group by patient_id, encounter_id, stay_id, or exact dates (birth_date, discharge_date,
  admit_date, encounter_date). Months and years are fine.
