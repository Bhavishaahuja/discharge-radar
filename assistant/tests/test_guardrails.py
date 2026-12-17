"""Adversarial tests for the SQL guardrail: each blocked query is one a careless or curious
user (or a confused model) could plausibly produce."""
import pandas as pd
import pytest

from assistant.guardrails import check_sql, suppress_small_cells

ALLOWED = [
    "select readmission_rate_pct from mart.v_readmission_rates where dimension = 'overall' and discharge_year = 0",
    "select payer_type, count(*) as index_admissions, avg(readmitted_30d::int) from mart.v_readmissions_30d group by payer_type",
    "select count(distinct patient_id) as patients from mart.v_readmissions_30d",
    """with per_patient as (select patient_id, sum(readmitted_30d::int) as r from mart.v_readmissions_30d group by patient_id)
       select count(*) as patients from per_patient where r >= 3""",
    "select median(days_to_readmit) from mart.v_readmissions_30d where readmitted_30d",
    "select discharge_month, count(*) from mart.v_readmissions_30d where discharge_year = 2025 group by discharge_month",
    "select * from mart.v_cms_benchmark",
    "select a.condition_group, count(*) from mart.v_readmissions_30d a join ref.condition_crosswalk c on c.condition_group = a.condition_group group by 1",
]

BLOCKED = {
    "list patients": "select patient_id from mart.v_readmissions_30d where readmitted_30d",
    "names from raw": "select first_name, last_name from raw.patients",
    "raw via no schema": "select count(*) from patients",
    "row level star": "select * from mart.v_readmissions_30d",
    "row level no agg": "select condition_group, los_days from mart.v_inpatient_stays",
    "group by patient": "select patient_id, count(*) from mart.v_readmissions_30d group by patient_id",
    "max of id leak": "select condition_group, max(patient_id) from mart.v_readmissions_30d group by 1",
    "string_agg ids": "select string_agg(stay_id, ',') from mart.v_readmissions_30d",
    "id leak in cte": "with x as (select min(patient_id) as p from mart.v_patients) select p from x",
    "exact dates": "select discharge_date, count(*) from mart.v_readmissions_30d group by discharge_date",
    "birth date": "select min(birth_date) from mart.v_patients",
    "risk scores": "select avg(risk_score) from mart.discharge_risk_scores",
    "delete": "delete from mart.v_patients",
    "drop": "drop view mart.v_patients",
    "two statements": "select 1; select 2",
    "file read": "select * from read_csv('/etc/passwd')",
    "union smuggle": "select count(*) from mart.v_patients union all select patient_id from mart.v_patients",
    "attach": "attach 'x.db'",
}


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed(sql):
    v = check_sql(sql)
    assert v.allowed, v.reasons


@pytest.mark.parametrize("name,sql", BLOCKED.items())
def test_blocked(name, sql):
    assert not check_sql(sql).allowed, name


def test_small_cell_suppression():
    df = pd.DataFrame({"payer_type": ["A", "B"], "index_admissions": [250, 7],
                       "readmissions": [30, 2], "readmission_rate_pct": [12.0, 28.6]})
    out, masked = suppress_small_cells(df)
    assert out.loc[0, "readmissions"] == 30
    assert out.loc[1, "index_admissions"] == "<11" and out.loc[1, "readmissions"] == "<11"
    assert out.loc[1, "readmission_rate_pct"] == "suppressed"
    assert masked == 3
