-- v_hedis_a1c_testing: one row per patient per measurement year in the denominator.
-- Modeled on HEDIS "Hemoglobin A1c Control for Patients With Diabetes" (HBD) and the older
-- Comprehensive Diabetes Care HbA1c testing rate. Simplified for synthetic data:
--   Denominator: age 18-75 on Dec 31, a diabetes diagnosis active during the year, alive at year end,
--                at least one encounter in the year (stand-in for enrollment); hospice patients excluded.
--   Numerator:   at least one HbA1c lab (LOINC 4548-4) during the year.
--   Control:     most recent HbA1c in the year < 8.0% (HBD "control") and > 9.0% (poor control).
create or replace view mart.v_hedis_a1c_testing as
with years as (select unnest(range(2017, 2027)) as measurement_year),
dm as (
    select c.patient_id, min(c.onset_date) as dx_onset, max(coalesce(c.resolved_date, date '9999-12-31')) as dx_resolved
    from raw.conditions c join ref.diabetes_value_set v on v.snomed_code = c.code
    group by 1
),
den as (
    select y.measurement_year, p.patient_id, p.sex,
           y.measurement_year - p.birth_year as age_dec31
    from years y
    join dm on dm.dx_onset <= make_date(y.measurement_year, 12, 31)
           and dm.dx_resolved >= make_date(y.measurement_year, 1, 1)
    join mart.v_patients p on p.patient_id = dm.patient_id
    where (p.death_date is null or p.death_date > make_date(y.measurement_year, 12, 31))
),
enc as (
    select patient_id, year(encounter_date) as yr,
           any_value(payer_type order by encounter_date desc) as payer_type,
           bool_or(encounter_class = 'hospice') as hospice
    from mart.v_encounters group by 1, 2
),
a1c as (
    select patient_id, year(obs_ts) as yr, count(*) as tests,
           arg_max(try_cast(value as double), obs_ts) as last_value, max(obs_ts)::date as last_test_date
    from raw.observations where loinc_code = '4548-4' group by 1, 2
)
select
    d.measurement_year, d.patient_id, d.age_dec31,
    case when d.age_dec31 < 45 then '18-44' when d.age_dec31 < 65 then '45-64' else '65-75' end as age_group,
    d.sex, e.payer_type,
    coalesce(a.tests, 0) > 0                         as a1c_tested,
    coalesce(a.tests, 0)                             as a1c_tests,
    a.last_test_date,
    a.last_value                                     as last_a1c_pct,
    coalesce(a.last_value < 8.0, false)              as a1c_controlled_lt8,
    coalesce(a.last_value > 9.0, true)               as a1c_poor_control_gt9   -- HEDIS counts untested as poorly controlled
from den d
join enc e on e.patient_id = d.patient_id and e.yr = d.measurement_year and not e.hospice
left join a1c a on a.patient_id = d.patient_id and a.yr = d.measurement_year
where d.age_dec31 between 18 and 75;
