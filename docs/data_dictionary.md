# Data dictionary

All views live in the `mart` schema of `warehouse/readmit.duckdb` and are rebuilt by `etl/load.py`.
Source data is synthetic (Synthea). Diagnoses arrive as SNOMED CT and are mapped to ICD-10-CM through
`ref.condition_crosswalk` (hand-curated for the 75 reason codes that appear on inpatient and ED encounters).
Synthea codes procedures in SNOMED CT (dental procedures in CDT), not CPT: CPT is licensed by the AMA and
no free generator ships it. Dental visits that Synthea files as inpatient are left out of `v_inpatient_stays`.

| View | Grain | Rows |
|---|---|---|
| [`v_patients`](#v_patients) | one row per synthetic patient, de-identified | 22,122 |
| [`v_encounters`](#v_encounters) | one row per encounter (all settings) from 2016 on, with the patient's age, payer and facility at the time of the visit | 1,167,887 |
| [`v_inpatient_stays`](#v_inpatient_stays) | one row per inpatient stay, classified for readmission logic | 14,757 |
| [`v_index_admissions`](#v_index_admissions) | every inpatient stay with the rule that decides whether it can start a 30-day readmission window | 14,757 |
| [`v_readmissions_30d`](#v_readmissions_30d) | one row per index admission (is_index = true) with its 30-day outcome | 4,060 |
| [`v_los_summary`](#v_los_summary) | length of stay by discharge month, hospital, service line and condition | 10,646 |
| [`v_cost_per_encounter`](#v_cost_per_encounter) | cost of each encounter in the study period, split into what the payer paid and what was left to the patient | 1,115,362 |
| [`v_readmission_rates`](#v_readmission_rates) | aggregated 30-day readmission rates in long format, ready for a dashboard | 1,299 |
| [`v_hedis_a1c_testing`](#v_hedis_a1c_testing) | one row per patient per measurement year in the denominator | 21,537 |
| [`v_hedis_followup_after_discharge`](#v_hedis_followup_after_discharge) | one row per index discharge with whether the patient was seen in an outpatient setting within 7 and 30 days | 3,901 |
| [`v_quality_measure_summary`](#v_quality_measure_summary) | the two HEDIS-style measures as numerator / denominator / rate, by measurement year and payer type | 300 |
| [`v_department_outliers`](#v_department_outliers) | observed vs expected 30-day readmissions by department (service line), overall and within each hospital, using indirect standardization | 588 |
| [`v_cms_benchmark`](#v_cms_benchmark) | our cohort's 30-day readmission rate next to real hospitals' rates from CMS Care Compare (Hospital Readmissions Reduction Program), for the condition cohorts CMS publishes | 6 |

## v_patients

one row per synthetic patient, de-identified. Names, SSN, street address and ZIP stay in raw.patients and are never exposed.

Source: [`sql/views/01_v_patients.sql`](../sql/views/01_v_patients.sql) · 22,122 rows

| Column | Type | Meaning |
|---|---|---|
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `birth_date` | DATE | Date of birth. |
| `birth_year` | BIGINT | Year of birth. |
| `death_date` | DATE | Date of death, if any. |
| `sex` | VARCHAR | Male / Female. |
| `race` | VARCHAR | Synthea race category. |
| `ethnicity` | VARCHAR | Synthea ethnicity category. |
| `county` | VARCHAR | County of residence. |
| `income_band` | VARCHAR | Household income band. |
| `source_run` | VARCHAR | Synthea run the record came from: all_ages or adults_45_95. |

## v_encounters

one row per encounter (all settings) from 2016 on, with the patient's age, payer and facility at the time of the visit.

Source: [`sql/views/02_v_encounters.sql`](../sql/views/02_v_encounters.sql) · 1,167,887 rows

| Column | Type | Meaning |
|---|---|---|
| `encounter_id` | VARCHAR | Encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `encounter_class` | VARCHAR | Setting: inpatient, emergency, ambulatory, outpatient, wellness, urgentcare, snf, hospice, home, virtual. |
| `encounter_snomed_code` | VARCHAR | SNOMED CT code of the encounter type. |
| `encounter_description` | VARCHAR | Encounter type description. |
| `start_ts` | TIMESTAMP | Encounter start timestamp (UTC). |
| `stop_ts` | TIMESTAMP | Encounter end timestamp (UTC). |
| `encounter_date` | DATE | Date the encounter started. |
| `reason_snomed_code` | VARCHAR | SNOMED CT code of the reason for the visit. |
| `reason_description` | VARCHAR | Reason for the visit. |
| `reason_icd10_code` | VARCHAR | ICD-10-CM code mapped from the SNOMED reason (ref.condition_crosswalk). |
| `age_at_encounter` | BIGINT | Age in whole years on the encounter date. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `sex` | VARCHAR | Male / Female. |
| `payer_id` | VARCHAR | Payer UUID. |
| `payer_name` | VARCHAR | Payer at the time of the encounter. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `hospital_city` | VARCHAR | Facility city. |
| `total_claim_cost` | DOUBLE | Total claim cost of the encounter (USD). |
| `payer_coverage` | DOUBLE | Amount the payer covered (USD). |
| `source_run` | VARCHAR | Synthea run the record came from: all_ages or adults_45_95. |

## v_inpatient_stays

one row per inpatient stay, classified for readmission logic. admission_type comes from the crosswalk (reason diagnosis); an ICU or isolation admission is always treated as acute, whatever the diagnosis. Dental visits are not hospital stays: Synthea v4 files some of them under the inpatient class, so any inpatient encounter with a dental (CDT) procedure or a dental reason is left out.

Source: [`sql/views/03_v_inpatient_stays.sql`](../sql/views/03_v_inpatient_stays.sql) · 14,757 rows

| Column | Type | Meaning |
|---|---|---|
| `stay_id` | VARCHAR | Inpatient encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `admit_ts` | TIMESTAMP | Admission timestamp. |
| `discharge_ts` | TIMESTAMP | Discharge timestamp. |
| `admit_date` | DATE | Admission date. |
| `discharge_date` | DATE | Discharge date. |
| `discharge_month` | DATE | First day of the discharge month. |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `los_days` | BIGINT | Length of stay: discharge date minus admission date (CMS convention; same-day = 0). |
| `los_days_exact` | DOUBLE | Length of stay in fractional days from timestamps. |
| `age_at_admit` | BIGINT | Age in whole years at admission. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `sex` | VARCHAR | Male / Female. |
| `payer_name` | VARCHAR | Payer at the time of the encounter. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `principal_dx_snomed` | VARCHAR | SNOMED CT reason code of the stay, used as the principal diagnosis. |
| `principal_dx_description` | VARCHAR | Principal diagnosis description. |
| `principal_dx_icd10` | VARCHAR | Principal diagnosis as ICD-10-CM. |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `cms_measure` | VARCHAR | CMS HRRP measure the condition maps to, if any (e.g. READM-30-HF-HRRP). |
| `admission_source` | VARCHAR | Synthea admission type (e.g. 'Admission to intensive care unit'). |
| `icu_flag` | BOOLEAN | Stay began with an ICU admission or transfer. |
| `admission_type` | VARCHAR | acute, planned_procedure, oncology_treatment, transplant, psych_rehab or obstetric. ICU/isolation admissions are always acute. |
| `is_planned` | BOOLEAN | True for planned procedures, cancer treatment, transplant and rehab stays (CMS Planned Readmission Algorithm, simplified). |
| `died_in_hospital` | BOOLEAN | Patient died between admission and discharge dates. |
| `death_date` | DATE | Date of death, if any. |
| `stay_cost` | DOUBLE | Total claim cost of the stay (USD). |
| `stay_payer_paid` | DOUBLE | Amount the payer covered (USD). |
| `source_run` | VARCHAR | Synthea run the record came from: all_ages or adults_45_95. |

## v_index_admissions

every inpatient stay with the rule that decides whether it can start a 30-day readmission window. Rules follow the spirit of the CMS Hospital-Wide Readmission measure. Filter is_index = true for the readmission denominator.

Source: [`sql/views/04_v_index_admissions.sql`](../sql/views/04_v_index_admissions.sql) · 14,757 rows

| Column | Type | Meaning |
|---|---|---|
| `stay_id` | VARCHAR | Inpatient encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `admit_ts` | TIMESTAMP | Admission timestamp. |
| `discharge_ts` | TIMESTAMP | Discharge timestamp. |
| `admit_date` | DATE | Admission date. |
| `discharge_date` | DATE | Discharge date. |
| `discharge_month` | DATE | First day of the discharge month. |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `los_days` | BIGINT | Length of stay: discharge date minus admission date (CMS convention; same-day = 0). |
| `los_days_exact` | DOUBLE | Length of stay in fractional days from timestamps. |
| `age_at_admit` | BIGINT | Age in whole years at admission. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `sex` | VARCHAR | Male / Female. |
| `payer_name` | VARCHAR | Payer at the time of the encounter. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `principal_dx_snomed` | VARCHAR | SNOMED CT reason code of the stay, used as the principal diagnosis. |
| `principal_dx_description` | VARCHAR | Principal diagnosis description. |
| `principal_dx_icd10` | VARCHAR | Principal diagnosis as ICD-10-CM. |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `cms_measure` | VARCHAR | CMS HRRP measure the condition maps to, if any (e.g. READM-30-HF-HRRP). |
| `admission_source` | VARCHAR | Synthea admission type (e.g. 'Admission to intensive care unit'). |
| `icu_flag` | BOOLEAN | Stay began with an ICU admission or transfer. |
| `admission_type` | VARCHAR | acute, planned_procedure, oncology_treatment, transplant, psych_rehab or obstetric. ICU/isolation admissions are always acute. |
| `is_planned` | BOOLEAN | True for planned procedures, cancer treatment, transplant and rehab stays (CMS Planned Readmission Algorithm, simplified). |
| `died_in_hospital` | BOOLEAN | Patient died between admission and discharge dates. |
| `death_date` | DATE | Date of death, if any. |
| `stay_cost` | DOUBLE | Total claim cost of the stay (USD). |
| `stay_payer_paid` | DOUBLE | Amount the payer covered (USD). |
| `source_run` | VARCHAR | Synthea run the record came from: all_ages or adults_45_95. |
| `next_admit_ts` | TIMESTAMP | Admission timestamp of the patient's next inpatient stay. |
| `exclusion_reason` | VARCHAR | Why the stay cannot start a 30-day window; null when it can. |
| `is_index` | BOOLEAN | True when the stay is an index admission (readmission denominator). |

## v_readmissions_30d

one row per index admission (is_index = true) with its 30-day outcome. Readmission = any UNPLANNED inpatient stay at any hospital that starts within 30 days of discharge. Planned stays (staged surgery, chemotherapy, transplant, rehab) are not counted, as in the CMS Planned Readmission Algorithm. ED visits that did not lead to admission are tracked separately.

Source: [`sql/views/05_v_readmissions_30d.sql`](../sql/views/05_v_readmissions_30d.sql) · 4,060 rows

| Column | Type | Meaning |
|---|---|---|
| `stay_id` | VARCHAR | Inpatient encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `admit_date` | DATE | Admission date. |
| `discharge_date` | DATE | Discharge date. |
| `discharge_month` | DATE | First day of the discharge month. |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `los_days` | BIGINT | Length of stay: discharge date minus admission date (CMS convention; same-day = 0). |
| `age_at_admit` | BIGINT | Age in whole years at admission. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `sex` | VARCHAR | Male / Female. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `payer_name` | VARCHAR | Payer at the time of the encounter. |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `cms_measure` | VARCHAR | CMS HRRP measure the condition maps to, if any (e.g. READM-30-HF-HRRP). |
| `principal_dx_icd10` | VARCHAR | Principal diagnosis as ICD-10-CM. |
| `icu_flag` | BOOLEAN | Stay began with an ICU admission or transfer. |
| `stay_cost` | DOUBLE | Total claim cost of the stay (USD). |
| `readmitted_30d` | BOOLEAN | An unplanned inpatient stay began 1-30 days after discharge. |
| `readmit_stay_id` | VARCHAR | stay_id of the first unplanned readmission, if any. |
| `days_to_readmit` | BIGINT | Days from discharge to the first unplanned readmission. |
| `readmit_condition_group` | VARCHAR | condition_group of the readmission. |
| `readmit_same_condition` | BOOLEAN | Readmission is in the same condition group as the index stay. |
| `readmit_cost` | DOUBLE | Total claim cost of the readmission (USD). |
| `ed_return_30d` | BOOLEAN | At least one ED visit within 30 days of discharge. |
| `any_acute_return_30d` | BOOLEAN | Readmitted or ED visit within 30 days (CMS 'excess days in acute care' idea). |
| `died_within_30d` | BOOLEAN | Patient died within 30 days of discharge. |

## v_los_summary

length of stay by discharge month, hospital, service line and condition. Sums are included so averages can be re-aggregated correctly (sum of days / sum of stays). Covers all adult inpatient stays discharged alive in the study period, planned or not.

Source: [`sql/views/06_v_los_summary.sql`](../sql/views/06_v_los_summary.sql) · 10,646 rows

| Column | Type | Meaning |
|---|---|---|
| `discharge_month` | DATE | First day of the discharge month. |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `stays` | BIGINT | Number of stays. |
| `total_los_days` | HUGEINT | Sum of length of stay in days (re-aggregate with this). |
| `avg_los_days` | DOUBLE | Mean length of stay. |
| `median_los_days` | DOUBLE | Median length of stay. |
| `long_stays_7plus` | HUGEINT | Stays of 7 days or longer. |
| `icu_stays` | HUGEINT | Stays that began in the ICU. |
| `total_cost` | DOUBLE | Total cost (USD). |

## v_cost_per_encounter

cost of each encounter in the study period, split into what the payer paid and what was left to the patient. Synthea costs are simulated claim amounts in USD.

Source: [`sql/views/07_v_cost_per_encounter.sql`](../sql/views/07_v_cost_per_encounter.sql) · 1,115,362 rows

| Column | Type | Meaning |
|---|---|---|
| `encounter_id` | VARCHAR | Encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `encounter_class` | VARCHAR | Setting: inpatient, emergency, ambulatory, outpatient, wellness, urgentcare, snf, hospice, home, virtual. |
| `encounter_date` | DATE | Date the encounter started. |
| `encounter_year` | BIGINT | Year the encounter started. |
| `hospital_id` | VARCHAR | Organization UUID of the facility. |
| `hospital_name` | VARCHAR | Facility name. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `payer_name` | VARCHAR | Payer at the time of the encounter. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `reason_icd10_code` | VARCHAR | ICD-10-CM code mapped from the SNOMED reason (ref.condition_crosswalk). |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `total_cost` | DOUBLE | Total cost (USD). |
| `payer_paid` | DOUBLE | Amount paid by the payer (USD). |
| `patient_paid` | DOUBLE | Amount left to the patient: total minus payer (USD). |
| `payer_share` | DOUBLE | payer_paid / total_cost. |

## v_readmission_rates

aggregated 30-day readmission rates in long format, ready for a dashboard. One row per (dimension, dimension_value, discharge_year). discharge_year = 0 means all years. dimension is one of: overall, condition_group, service_line, payer_type, age_group, sex, hospital.

Source: [`sql/views/08_v_readmission_rates.sql`](../sql/views/08_v_readmission_rates.sql) · 1,299 rows

| Column | Type | Meaning |
|---|---|---|
| `dimension` | VARCHAR | Breakdown: overall, condition_group, service_line, payer_type, age_group, sex or hospital. |
| `dimension_value` | VARCHAR | Value of the breakdown (e.g. 'Medicare'). |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `index_admissions` | BIGINT | Number of index admissions (denominator). |
| `readmissions` | HUGEINT | Number of index admissions followed by an unplanned readmission. |
| `readmission_rate_pct` | DOUBLE | 100 x readmissions / index_admissions. |
| `ed_returns` | HUGEINT | Index admissions followed by an ED visit within 30 days. |
| `acute_return_rate_pct` | DOUBLE | 100 x share of index admissions with a readmission or ED visit within 30 days. |
| `avg_index_los_days` | DOUBLE | Mean length of stay of the index admissions. |
| `avg_index_cost` | DOUBLE | Mean cost of the index admissions (USD). |
| `total_readmission_cost` | DOUBLE | Sum of readmission stay costs (USD). |

## v_hedis_a1c_testing

one row per patient per measurement year in the denominator. Modeled on HEDIS "Hemoglobin A1c Control for Patients With Diabetes" (HBD) and the older Comprehensive Diabetes Care HbA1c testing rate. Simplified for synthetic data: Denominator: age 18-75 on Dec 31, a diabetes diagnosis active during the year, alive at year end, at least one encounter in the year (stand-in for enrollment); hospice patients excluded. Numerator:   at least one HbA1c lab (LOINC 4548-4) during the year. Control:     most recent HbA1c in the year < 8.0% (HBD "control") and > 9.0% (poor control).

Source: [`sql/views/09_v_hedis_a1c_testing.sql`](../sql/views/09_v_hedis_a1c_testing.sql) · 21,537 rows

| Column | Type | Meaning |
|---|---|---|
| `measurement_year` | BIGINT | Calendar year the measure covers. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `age_dec31` | BIGINT | Age on Dec 31 of the measurement year. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `sex` | VARCHAR | Male / Female. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `a1c_tested` | BOOLEAN | At least one HbA1c test (LOINC 4548-4) in the year. |
| `a1c_tests` | BIGINT | Number of HbA1c tests in the year. |
| `last_test_date` | DATE | Date of the last HbA1c test in the year. |
| `last_a1c_pct` | DOUBLE | Most recent HbA1c value in the year (%). |
| `a1c_controlled_lt8` | BOOLEAN | Most recent HbA1c < 8.0%. |
| `a1c_poor_control_gt9` | BOOLEAN | Most recent HbA1c > 9.0%, or no test (HEDIS convention). |

## v_hedis_followup_after_discharge

one row per index discharge with whether the patient was seen in an outpatient setting within 7 and 30 days. Modeled on HEDIS Transitions of Care "patient engagement after inpatient discharge" and the 7/30-day windows of HEDIS FUH. Denominator: index admissions (v_index_admissions.is_index) for patients alive 30 days after discharge and not readmitted on the day of discharge. Numerator:   ambulatory, outpatient, wellness, virtual or home visit 1-7 (or 1-30) days after discharge, and before any readmission.

Source: [`sql/views/10_v_hedis_followup_after_discharge.sql`](../sql/views/10_v_hedis_followup_after_discharge.sql) · 3,901 rows

| Column | Type | Meaning |
|---|---|---|
| `stay_id` | VARCHAR | Inpatient encounter UUID. |
| `patient_id` | VARCHAR | Synthetic patient UUID. Never shown by the assistant. |
| `discharge_date` | DATE | Discharge date. |
| `discharge_year` | BIGINT | Discharge year (0 = all years in v_readmission_rates). |
| `hospital_name` | VARCHAR | Facility name. |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `condition_group` | VARCHAR | Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...). |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `age_group` | VARCHAR | 0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75). |
| `readmitted_30d` | BOOLEAN | An unplanned inpatient stay began 1-30 days after discharge. |
| `days_to_readmit` | BIGINT | Days from discharge to the first unplanned readmission. |
| `days_to_first_followup` | BIGINT | Days from discharge to the first outpatient, wellness, virtual or home visit within 30 days. |
| `followup_7d` | BOOLEAN | Seen within 7 days of discharge, before any readmission. |
| `followup_30d` | BOOLEAN | Seen within 30 days of discharge, before any readmission. |

## v_quality_measure_summary

the two HEDIS-style measures as numerator / denominator / rate, by measurement year and payer type. payer_type = 'All' rows give the overall rate.

Source: [`sql/views/11_v_quality_measure_summary.sql`](../sql/views/11_v_quality_measure_summary.sql) · 300 rows

| Column | Type | Meaning |
|---|---|---|
| `measure` | VARCHAR | Measure name. |
| `direction` | VARCHAR | Whether higher or lower is better. |
| `measurement_year` | BIGINT | Calendar year the measure covers. |
| `payer_type` | VARCHAR | Medicare, Medicaid, Dual eligible, Commercial or Uninsured. |
| `denominator` | BIGINT | Eligible population. |
| `numerator` | HUGEINT | Population meeting the measure. |
| `rate_pct` | DOUBLE | 100 x numerator / denominator. |

## v_department_outliers

observed vs expected 30-day readmissions by department (service line), overall and within each hospital, using indirect standardization. level = 'service_line':          a department across all hospitals. Expected = what the department's patients would have had at the overall rate for their age group. level = 'hospital_service_line': a department within one hospital. Expected = what its patients would have had at the cohort-wide rate for their condition and age group (adjusts for case mix, so it compares hospitals treating similar patients). z_score uses the binomial variance of the expected count. Flags need at least 25 index admissions.

Source: [`sql/views/12_v_department_outliers.sql`](../sql/views/12_v_department_outliers.sql) · 588 rows

| Column | Type | Meaning |
|---|---|---|
| `level` | VARCHAR | 'service_line' (department across all hospitals) or 'hospital_service_line'. |
| `hospital_name` | VARCHAR | Facility name. |
| `service_line` | VARCHAR | Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...). |
| `index_admissions` | BIGINT | Number of index admissions (denominator). |
| `observed` | HUGEINT | Observed readmissions. |
| `expected` | DOUBLE | Expected readmissions from indirect standardization. |
| `observed_rate_pct` | DOUBLE | 100 x observed / index_admissions. |
| `expected_rate_pct` | DOUBLE | 100 x expected / index_admissions. |
| `oe_ratio` | DOUBLE | Observed / expected. Above 1 = more readmissions than the case mix predicts. |
| `z_score` | DOUBLE | (observed - expected) / binomial standard deviation of expected. |
| `outlier_flag` | VARCHAR | Higher than expected (z > 1.96), Lower than expected (z < -1.96), As expected, or Too few cases (< 25). |

## v_cms_benchmark

our cohort's 30-day readmission rate next to real hospitals' rates from CMS Care Compare (Hospital Readmissions Reduction Program), for the condition cohorts CMS publishes. CMS figures are risk-standardized "predicted" rates for Medicare fee-for-service patients 65+, so the like-for-like comparison is our 65+ column. Ours are crude (not risk-adjusted).

Source: [`sql/views/13_v_cms_benchmark.sql`](../sql/views/13_v_cms_benchmark.sql) · 6 rows

| Column | Type | Meaning |
|---|---|---|
| `measure_name` | VARCHAR | CMS HRRP measure id. |
| `measure_label` | VARCHAR | Plain-English measure name. |
| `our_condition_groups` | VARCHAR | Our condition groups mapped to the measure. |
| `our_index_admissions` | BIGINT | Our index admissions for the measure (all adults). |
| `our_rate_pct` | DOUBLE | Our crude readmission rate, all adults. |
| `our_index_admissions_65plus` | BIGINT | Our index admissions, age 65+. |
| `our_rate_65plus_pct` | DOUBLE | Our crude readmission rate, age 65+ (comparable to CMS). |
| `cms_national_median_pct` | DOUBLE | Median predicted readmission rate across U.S. hospitals. |
| `cms_national_p10_pct` | DOUBLE | 10th percentile of hospital rates. |
| `cms_national_p90_pct` | DOUBLE | 90th percentile of hospital rates. |
| `cms_illinois_median_pct` | DOUBLE | Median rate across Illinois hospitals. |
| `cms_illinois_hospitals` | BIGINT | Illinois hospitals with a reported rate. |
| `cms_hospitals_reporting` | BIGINT | U.S. hospitals with a reported rate. |
| `gap_vs_national_pts` | DOUBLE | Our 65+ rate minus the national median, in percentage points. |
| `pct_of_cms_hospitals_below_us` | DOUBLE | Share of CMS hospitals whose rate is lower than ours. |
| `cms_period_start` | VARCHAR | Start of the CMS performance period. |
| `cms_period_end` | VARCHAR | End of the CMS performance period. |
