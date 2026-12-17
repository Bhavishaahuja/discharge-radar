"""Export dashboard-ready CSV extracts (aggregate only) for Power BI / Tableau.

    python dashboard/export_extracts.py      # writes dashboard/extracts/*.csv

Every file is aggregated: no patient or encounter identifiers leave the warehouse.
"""
import pathlib

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "dashboard" / "extracts"

EXTRACTS = {
    # Fact table for slicing: one row per month x condition x payer x age x sex x hospital.
    "readmission_fact_monthly": """
        select discharge_month, discharge_year, condition_group, service_line, payer_type, age_group, sex,
               hospital_name,
               count(*)                          as index_admissions,
               sum(readmitted_30d::int)          as readmissions,
               sum(ed_return_30d::int)           as ed_returns,
               sum(any_acute_return_30d::int)    as acute_returns,
               sum(los_days)                     as total_los_days,
               round(sum(stay_cost), 2)          as total_index_cost,
               round(sum(coalesce(readmit_cost, 0)), 2) as total_readmission_cost
        from mart.v_readmissions_30d
        group by all order by discharge_month""",
    "readmission_rates": "select * from mart.v_readmission_rates order by dimension, dimension_value, discharge_year",
    "department_outliers": "select * from mart.v_department_outliers order by level, oe_ratio desc",
    "quality_measures": "select * from mart.v_quality_measure_summary order by measure, measurement_year, payer_type",
    "cms_benchmark": "select * from mart.v_cms_benchmark",
    "los_summary": """
        select discharge_month, service_line, condition_group, payer_type, age_group,
               sum(stays) as stays, sum(total_los_days) as total_los_days, sum(long_stays_7plus) as long_stays_7plus,
               sum(icu_stays) as icu_stays, round(sum(total_cost), 2) as total_cost
        from mart.v_los_summary group by all order by discharge_month""",
    "risk_deciles": """
        select risk_decile, count(*) as discharges, sum(readmitted_30d) as readmissions,
               round(100.0 * avg(readmitted_30d), 2) as readmission_rate_pct,
               round(100 * min(risk_score), 2) as min_score_pct, round(100 * max(risk_score), 2) as max_score_pct
        from mart.discharge_risk_scores group by 1 order by 1""",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(ROOT / "warehouse" / "readmit.duckdb"), read_only=True)
    for name, sql in EXTRACTS.items():
        df = con.execute(sql).df()
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(f"  {name:28s} {len(df):>7,} rows")


if __name__ == "__main__":
    main()
