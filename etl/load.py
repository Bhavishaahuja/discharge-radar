"""Load Synthea CSV exports, reference tables and CMS data into DuckDB.

    python etl/load.py

Creates warehouse/readmit.duckdb with three schemas:
  raw  - Synthea tables as generated (synthetic PHI included; never exposed to the assistant)
  ref  - hand-curated reference tables (SNOMED->ICD-10 crosswalk, value sets, parameters)
  cms  - CMS Care Compare Hospital Readmissions Reduction Program file, if downloaded
Then runs every file in sql/views/ in name order to build the analytics views.
"""
import os
import pathlib
import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[1]
DB = ROOT / "warehouse" / "readmit.duckdb"
RUNS = {  # Synthea output folder -> label
    "synthea": "all_ages",
    "synthea_adults": "adults_45_95",
}
if os.environ.get("READMIT_RUNS"):  # e.g. READMIT_RUNS=synthea to build from one run only
    RUNS = {k: v for k, v in RUNS.items() if k in os.environ["READMIT_RUNS"].split(",")}
AS_OF = "2026-12-17"  # last day of simulated data
STUDY_START = "2017-01-01"


def csv(run: str, table: str) -> str:
    return str(ROOT / "data" / "raw" / run / "csv" / f"{table}.csv")


def union_sql(table: str, select: str = "*", where: str = "") -> str:
    parts = []
    for run, label in RUNS.items():
        if not pathlib.Path(csv(run, table)).exists():
            continue
        parts.append(
            f"select {select}, '{label}' as source_run from read_csv('{csv(run, table)}', header=true, "
            f"all_varchar=true) {where}"
        )
    return "\nunion all\n".join(parts)


def main() -> None:
    DB.parent.mkdir(exist_ok=True)
    if DB.exists():
        DB.unlink()
    con = duckdb.connect(str(DB))
    con.execute("set TimeZone='UTC'")
    for s in ("raw", "ref", "cms"):
        con.execute(f"create schema {s}")

    # --- raw: everything read as text, then typed here so both runs line up exactly
    con.execute(f"""
        create table raw.patients as
        select Id as patient_id, BIRTHDATE::date as birth_date, nullif(DEATHDATE,'')::date as death_date,
               SSN as ssn, FIRST as first_name, LAST as last_name, ADDRESS as address, CITY as city,
               COUNTY as county, ZIP as zip, GENDER as sex, RACE as race, ETHNICITY as ethnicity,
               MARITAL as marital, INCOME::bigint as income, source_run
        from ({union_sql('patients')})""")
    con.execute(f"""
        create table raw.encounters as
        select Id as encounter_id, START::timestamptz::timestamp as start_ts, STOP::timestamptz::timestamp as stop_ts,
               PATIENT as patient_id, ORGANIZATION as organization_id, PROVIDER as provider_id, PAYER as payer_id,
               ENCOUNTERCLASS as encounter_class, CODE as encounter_code, DESCRIPTION as encounter_description,
               BASE_ENCOUNTER_COST::double as base_cost, TOTAL_CLAIM_COST::double as total_claim_cost,
               PAYER_COVERAGE::double as payer_coverage, nullif(REASONCODE,'') as reason_code,
               nullif(REASONDESCRIPTION,'') as reason_description, source_run
        from ({union_sql('encounters')})""")
    con.execute(f"""
        create table raw.conditions as
        select START::date as onset_date, nullif(STOP,'')::date as resolved_date, PATIENT as patient_id,
               ENCOUNTER as encounter_id, SYSTEM as code_system, CODE as code, DESCRIPTION as description, source_run
        from ({union_sql('conditions')})""")
    # Only the lab results the quality measures need (HbA1c, LOINC 4548-4); the full file is ~4M rows per run.
    con.execute(f"""
        create table raw.observations as
        select DATE::timestamptz::timestamp as obs_ts, PATIENT as patient_id, ENCOUNTER as encounter_id,
               CODE as loinc_code, DESCRIPTION as description, VALUE as value, UNITS as units, source_run
        from ({union_sql('observations', where="where CODE in ('4548-4')")})""")
    con.execute(f"""
        create table raw.procedures as
        select START::timestamptz::timestamp as start_ts, PATIENT as patient_id, ENCOUNTER as encounter_id,
               SYSTEM as code_system, CODE as code, DESCRIPTION as description, BASE_COST::double as base_cost, source_run
        from ({union_sql('procedures', where="where START >= '2016-01-01'")})""")
    # Reference tables are generated from the same Illinois facility list in each run: keep one copy.
    con.execute(f"""
        create table raw.organizations as
        select distinct on (Id) Id as organization_id, NAME as name, CITY as city, STATE as state, ZIP as zip,
               LAT::double as lat, LON::double as lon
        from ({union_sql('organizations')})""")
    con.execute(f"""
        create table raw.payers as
        select distinct on (Id) Id as payer_id, NAME as payer_name, OWNERSHIP as ownership
        from ({union_sql('payers')})""")

    # --- ref
    con.execute(f"""create table ref.condition_crosswalk as
        select * from read_csv('{ROOT / 'ref' / 'condition_crosswalk.csv'}', header=true,
                               types={{'snomed_code':'VARCHAR'}})""")
    con.execute(f"""create table ref.params as select
        date '{AS_OF}' as as_of_date, date '{STUDY_START}' as study_start,
        date '{AS_OF}' - interval 30 day as index_window_end""")
    # Diabetes value set for the HEDIS-style A1c measure: every SNOMED diagnosis that names
    # type 1/type 2 diabetes mellitus or a diabetic complication. Prediabetes is excluded.
    con.execute("""create table ref.diabetes_value_set as
        select distinct code as snomed_code, description from raw.conditions
        where (description ilike '%diabetes mellitus%' or description ilike '%diabetic%')
          and description not ilike '%prediabetes%'""")

    # --- cms
    hrrp = ROOT / "data" / "raw" / "cms" / "hrrp.csv"
    if hrrp.exists():
        # Stage as text first: CMS uses "N/A" and "Too Few to Report" inside numeric columns.
        con.execute(f"""create temp table hrrp_text as
            select * from read_csv('{hrrp}', header=true, all_varchar=true, sample_size=-1)""")
        con.execute("""create table cms.hrrp as
            select "Facility Name" as facility_name, "Facility ID" as facility_id, State as state,
                   "Measure Name" as measure_name,
                   try_cast("Number of Discharges" as int) as discharges,
                   try_cast("Excess Readmission Ratio" as double) as excess_readmission_ratio,
                   try_cast("Predicted Readmission Rate" as double) as predicted_rate_pct,
                   try_cast("Expected Readmission Rate" as double) as expected_rate_pct,
                   try_cast("Number of Readmissions" as int) as readmissions,
                   "Start Date" as period_start, "End Date" as period_end
            from hrrp_text""")
        con.execute("drop table hrrp_text")
    else:
        print("NOTE: data/raw/cms/hrrp.csv not found; run etl/fetch_cms.py. CMS benchmark view will be empty.")
        con.execute("""create table cms.hrrp (facility_name varchar, facility_id varchar, state varchar,
            measure_name varchar, discharges int, excess_readmission_ratio double, predicted_rate_pct double,
            expected_rate_pct double, readmissions int, period_start varchar, period_end varchar)""")

    build_views(con)
    for (name, n) in con.execute("""
            select schema_name||'.'||table_name, estimated_size from duckdb_tables() order by 1""").fetchall():
        print(f"  {name:32s} {n:>10,}")
    con.close()


def build_views(con) -> None:
    for f in sorted((ROOT / "sql" / "views").glob("*.sql")):
        con.execute(f.read_text())
        print(f"  built {f.stem}")


if __name__ == "__main__":
    main()
