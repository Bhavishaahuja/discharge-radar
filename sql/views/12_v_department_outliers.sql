-- v_department_outliers: observed vs expected 30-day readmissions by department (service line),
-- overall and within each hospital, using indirect standardization.
--   level = 'service_line':          a department across all hospitals. Expected = what the department's
--                                    patients would have had at the overall rate for their age group.
--   level = 'hospital_service_line': a department within one hospital. Expected = what its patients would
--                                    have had at the cohort-wide rate for their condition and age group
--                                    (adjusts for case mix, so it compares hospitals treating similar patients).
-- z_score uses the binomial variance of the expected count. Flags need at least 25 index admissions.
create or replace view mart.v_department_outliers as
with r as (select * from mart.v_readmissions_30d),
p_age  as (select age_group, avg(readmitted_30d::double) as p from r group by 1),
p_cond as (select condition_group, age_group, avg(readmitted_30d::double) as p from r group by 1, 2),
x as (
    select r.*, pa.p as p_age, pc.p as p_cond
    from r join p_age pa using (age_group) join p_cond pc using (condition_group, age_group)
),
lvl as (
    select 'service_line' as level, 'All hospitals' as hospital_name, service_line,
           count(*) as index_admissions, sum(readmitted_30d::int) as observed,
           sum(p_age) as expected, sum(p_age * (1 - p_age)) as var_expected
    from x group by service_line
    union all
    select 'hospital_service_line', hospital_name, service_line,
           count(*), sum(readmitted_30d::int), sum(p_cond), sum(p_cond * (1 - p_cond))
    from x group by hospital_name, service_line
)
select
    level, hospital_name, service_line, index_admissions, observed,
    round(expected, 1)                                              as expected,
    round(100.0 * observed / index_admissions, 2)                   as observed_rate_pct,
    round(100.0 * expected / index_admissions, 2)                   as expected_rate_pct,
    round(observed / nullif(expected, 0), 2)                        as oe_ratio,
    round((observed - expected) / nullif(sqrt(var_expected), 0), 2) as z_score,
    case when index_admissions < 25                                 then 'Too few cases'
         when (observed - expected) / nullif(sqrt(var_expected), 0) >  1.96 then 'Higher than expected'
         when (observed - expected) / nullif(sqrt(var_expected), 0) < -1.96 then 'Lower than expected'
         else 'As expected' end                                     as outlier_flag
from lvl;
