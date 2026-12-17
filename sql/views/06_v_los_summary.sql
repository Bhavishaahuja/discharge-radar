-- v_los_summary: length of stay by discharge month, hospital, service line and condition.
-- Sums are included so averages can be re-aggregated correctly (sum of days / sum of stays).
-- Covers all adult inpatient stays discharged alive in the study period, planned or not.
create or replace view mart.v_los_summary as
select
    discharge_month, discharge_year, hospital_id, hospital_name, service_line, condition_group, payer_type, age_group,
    count(*)                                         as stays,
    sum(los_days)                                    as total_los_days,
    round(avg(los_days), 2)                          as avg_los_days,
    median(los_days)                                 as median_los_days,
    sum(case when los_days >= 7 then 1 else 0 end)   as long_stays_7plus,
    sum(icu_flag::int)                               as icu_stays,
    round(sum(stay_cost), 2)                         as total_cost
from mart.v_inpatient_stays, ref.params p
where age_at_admit >= 18 and not died_in_hospital and discharge_date >= p.study_start
group by all;
