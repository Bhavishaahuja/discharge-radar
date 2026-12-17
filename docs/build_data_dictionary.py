"""Generate docs/data_dictionary.md from the live views.

    python docs/build_data_dictionary.py

Purpose and rules come from each view's header comment in sql/views/; columns and types come from
DuckDB; column meanings come from the GLOSSARY below. A column missing from the glossary fails the
build, so the dictionary cannot fall behind the SQL.
"""
import pathlib
import sys

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[1]

GLOSSARY = {
    # identifiers & time
    "patient_id": "Synthetic patient UUID. Never shown by the assistant.",
    "encounter_id": "Encounter UUID.", "stay_id": "Inpatient encounter UUID.",
    "readmit_stay_id": "stay_id of the first unplanned readmission, if any.",
    "birth_date": "Date of birth.", "birth_year": "Year of birth.", "death_date": "Date of death, if any.",
    "start_ts": "Encounter start timestamp (UTC).", "stop_ts": "Encounter end timestamp (UTC).",
    "encounter_date": "Date the encounter started.", "encounter_year": "Year the encounter started.",
    "admit_ts": "Admission timestamp.", "discharge_ts": "Discharge timestamp.",
    "admit_date": "Admission date.", "discharge_date": "Discharge date.",
    "discharge_month": "First day of the discharge month.", "discharge_year": "Discharge year (0 = all years in v_readmission_rates).",
    "measurement_year": "Calendar year the measure covers.",
    # demographics
    "sex": "Male / Female.", "race": "Synthea race category.", "ethnicity": "Synthea ethnicity category.",
    "county": "County of residence.", "income_band": "Household income band.",
    "age_at_encounter": "Age in whole years on the encounter date.", "age_at_admit": "Age in whole years at admission.",
    "age_dec31": "Age on Dec 31 of the measurement year.",
    "age_group": "0-17, 18-44, 45-64, 65-74, 75-84, 85+ (A1c measure: 18-44, 45-64, 65-75).",
    # payer & facility
    "payer_id": "Payer UUID.", "payer_name": "Payer at the time of the encounter.",
    "payer_type": "Medicare, Medicaid, Dual eligible, Commercial or Uninsured.",
    "hospital_id": "Organization UUID of the facility.", "hospital_name": "Facility name.",
    "hospital_city": "Facility city.",
    # clinical coding
    "encounter_class": "Setting: inpatient, emergency, ambulatory, outpatient, wellness, urgentcare, snf, hospice, home, virtual.",
    "encounter_snomed_code": "SNOMED CT code of the encounter type.", "encounter_description": "Encounter type description.",
    "reason_snomed_code": "SNOMED CT code of the reason for the visit.", "reason_description": "Reason for the visit.",
    "reason_icd10_code": "ICD-10-CM code mapped from the SNOMED reason (ref.condition_crosswalk).",
    "principal_dx_snomed": "SNOMED CT reason code of the stay, used as the principal diagnosis.",
    "principal_dx_description": "Principal diagnosis description.", "principal_dx_icd10": "Principal diagnosis as ICD-10-CM.",
    "condition_group": "Clinical grouping of the principal diagnosis (Heart failure, Acute MI, COPD, ...).",
    "service_line": "Department responsible for the condition (Cardiology, Pulmonology, Oncology, ...).",
    "cms_measure": "CMS HRRP measure the condition maps to, if any (e.g. READM-30-HF-HRRP).",
    "admission_source": "Synthea admission type (e.g. 'Admission to intensive care unit').",
    "admission_type": "acute, planned_procedure, oncology_treatment, transplant, psych_rehab or obstetric. ICU/isolation admissions are always acute.",
    "is_planned": "True for planned procedures, cancer treatment, transplant and rehab stays (CMS Planned Readmission Algorithm, simplified).",
    "icu_flag": "Stay began with an ICU admission or transfer.",
    "died_in_hospital": "Patient died between admission and discharge dates.",
    # stays & readmissions
    "los_days": "Length of stay: discharge date minus admission date (CMS convention; same-day = 0).",
    "los_days_exact": "Length of stay in fractional days from timestamps.",
    "stay_cost": "Total claim cost of the stay (USD).", "stay_payer_paid": "Amount the payer covered (USD).",
    "next_admit_ts": "Admission timestamp of the patient's next inpatient stay.",
    "exclusion_reason": "Why the stay cannot start a 30-day window; null when it can.",
    "is_index": "True when the stay is an index admission (readmission denominator).",
    "readmitted_30d": "An unplanned inpatient stay began 1-30 days after discharge.",
    "days_to_readmit": "Days from discharge to the first unplanned readmission.",
    "readmit_condition_group": "condition_group of the readmission.",
    "readmit_same_condition": "Readmission is in the same condition group as the index stay.",
    "readmit_cost": "Total claim cost of the readmission (USD).",
    "ed_return_30d": "At least one ED visit within 30 days of discharge.",
    "any_acute_return_30d": "Readmitted or ED visit within 30 days (CMS 'excess days in acute care' idea).",
    "died_within_30d": "Patient died within 30 days of discharge.",
    # aggregates
    "dimension": "Breakdown: overall, condition_group, service_line, payer_type, age_group, sex or hospital.",
    "dimension_value": "Value of the breakdown (e.g. 'Medicare').",
    "index_admissions": "Number of index admissions (denominator).", "readmissions": "Number of index admissions followed by an unplanned readmission.",
    "readmission_rate_pct": "100 x readmissions / index_admissions.", "ed_returns": "Index admissions followed by an ED visit within 30 days.",
    "acute_return_rate_pct": "100 x share of index admissions with a readmission or ED visit within 30 days.",
    "avg_index_los_days": "Mean length of stay of the index admissions.", "avg_index_cost": "Mean cost of the index admissions (USD).",
    "total_readmission_cost": "Sum of readmission stay costs (USD).",
    "stays": "Number of stays.", "total_los_days": "Sum of length of stay in days (re-aggregate with this).",
    "avg_los_days": "Mean length of stay.", "median_los_days": "Median length of stay.",
    "long_stays_7plus": "Stays of 7 days or longer.", "icu_stays": "Stays that began in the ICU.", "total_cost": "Total cost (USD).",
    "payer_paid": "Amount paid by the payer (USD).", "patient_paid": "Amount left to the patient: total minus payer (USD).",
    "payer_share": "payer_paid / total_cost.",
    "total_claim_cost": "Total claim cost of the encounter (USD).", "payer_coverage": "Amount the payer covered (USD).",
    # quality measures
    "a1c_tested": "At least one HbA1c test (LOINC 4548-4) in the year.", "a1c_tests": "Number of HbA1c tests in the year.",
    "last_test_date": "Date of the last HbA1c test in the year.", "last_a1c_pct": "Most recent HbA1c value in the year (%).",
    "a1c_controlled_lt8": "Most recent HbA1c < 8.0%.", "a1c_poor_control_gt9": "Most recent HbA1c > 9.0%, or no test (HEDIS convention).",
    "days_to_first_followup": "Days from discharge to the first outpatient, wellness, virtual or home visit within 30 days.",
    "followup_7d": "Seen within 7 days of discharge, before any readmission.", "followup_30d": "Seen within 30 days of discharge, before any readmission.",
    "measure": "Measure name.", "direction": "Whether higher or lower is better.",
    "denominator": "Eligible population.", "numerator": "Population meeting the measure.", "rate_pct": "100 x numerator / denominator.",
    # outliers
    "level": "'service_line' (department across all hospitals) or 'hospital_service_line'.",
    "observed": "Observed readmissions.", "expected": "Expected readmissions from indirect standardization.",
    "observed_rate_pct": "100 x observed / index_admissions.", "expected_rate_pct": "100 x expected / index_admissions.",
    "oe_ratio": "Observed / expected. Above 1 = more readmissions than the case mix predicts.",
    "z_score": "(observed - expected) / binomial standard deviation of expected.",
    "outlier_flag": "Higher than expected (z > 1.96), Lower than expected (z < -1.96), As expected, or Too few cases (< 25).",
    # CMS
    "measure_name": "CMS HRRP measure id.", "measure_label": "Plain-English measure name.",
    "our_condition_groups": "Our condition groups mapped to the measure.",
    "our_index_admissions": "Our index admissions for the measure (all adults).", "our_rate_pct": "Our crude readmission rate, all adults.",
    "our_index_admissions_65plus": "Our index admissions, age 65+.", "our_rate_65plus_pct": "Our crude readmission rate, age 65+ (comparable to CMS).",
    "cms_national_median_pct": "Median predicted readmission rate across U.S. hospitals.",
    "cms_national_p10_pct": "10th percentile of hospital rates.", "cms_national_p90_pct": "90th percentile of hospital rates.",
    "cms_illinois_median_pct": "Median rate across Illinois hospitals.", "cms_illinois_hospitals": "Illinois hospitals with a reported rate.",
    "cms_hospitals_reporting": "U.S. hospitals with a reported rate.",
    "gap_vs_national_pts": "Our 65+ rate minus the national median, in percentage points.",
    "pct_of_cms_hospitals_below_us": "Share of CMS hospitals whose rate is lower than ours.",
    "cms_period_start": "Start of the CMS performance period.", "cms_period_end": "End of the CMS performance period.",
    "source_run": "Synthea run the record came from: all_ages or adults_45_95.",
}


def header(path: pathlib.Path) -> str:
    lines = []
    for line in path.read_text().splitlines():
        if not line.startswith("--"):
            break
        lines.append(line[2:].strip())
    first, rest = lines[0].split(":", 1) if lines else ("", "")
    return (rest.strip() + " " + " ".join(lines[1:])).strip()


def main() -> int:
    con = duckdb.connect(str(ROOT / "warehouse" / "readmit.duckdb"), read_only=True)
    n_codes = con.execute("select count(*) from ref.condition_crosswalk").fetchone()[0]
    out = ["# Data dictionary", "",
           "All views live in the `mart` schema of `warehouse/readmit.duckdb` and are rebuilt by `etl/load.py`.",
           "Source data is synthetic (Synthea). Diagnoses arrive as SNOMED CT and are mapped to ICD-10-CM through",
           f"`ref.condition_crosswalk` (hand-curated for the {n_codes} reason codes that appear on inpatient and ED encounters).",
           "Synthea codes procedures in SNOMED CT (dental procedures in CDT), not CPT: CPT is licensed by the AMA and",
           "no free generator ships it. Dental visits that Synthea files as inpatient are left out of `v_inpatient_stays`.", "",
           "| View | Grain | Rows |", "|---|---|---|"]
    sections, missing = [], []
    for f in sorted((ROOT / "sql" / "views").glob("*.sql")):
        view = f.stem.split("_", 1)[1]
        rows = con.execute(f"select count(*) from mart.{view}").fetchone()[0]
        desc = header(f)
        out.append(f"| [`{view}`](#{view}) | {desc.split('.')[0]} | {rows:,} |")
        cols = con.execute(f"describe mart.{view}").fetchall()
        sec = [f"## {view}", "", desc, "", f"Source: [`sql/views/{f.name}`](../sql/views/{f.name}) · {rows:,} rows", "",
               "| Column | Type | Meaning |", "|---|---|---|"]
        for name, typ, *_ in cols:
            if name not in GLOSSARY:
                missing.append(f"{view}.{name}")
            sec.append(f"| `{name}` | {typ} | {GLOSSARY.get(name, '')} |")
        sections.append("\n".join(sec))
    if missing:
        print("Columns missing from GLOSSARY:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    (ROOT / "docs" / "data_dictionary.md").write_text("\n".join(out) + "\n\n" + "\n\n".join(sections) + "\n")
    print("wrote docs/data_dictionary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
