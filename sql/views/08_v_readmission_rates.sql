-- v_readmission_rates: aggregated 30-day readmission rates in long format, ready for a dashboard.
-- One row per (dimension, dimension_value, discharge_year). discharge_year = 0 means all years.
-- dimension is one of: overall, condition_group, service_line, payer_type, age_group, sex, hospital.
create or replace view mart.v_readmission_rates as
with long as (
    unpivot (
        select 'All' as overall, condition_group, service_line, payer_type, age_group, sex,
               hospital_name as hospital, discharge_year, readmitted_30d, ed_return_30d,
               any_acute_return_30d, los_days, stay_cost, readmit_cost
        from mart.v_readmissions_30d
    ) on overall, condition_group, service_line, payer_type, age_group, sex, hospital
      into name dimension value dimension_value
)
select
    dimension, dimension_value,
    coalesce(discharge_year, 0)                                 as discharge_year,
    count(*)                                                    as index_admissions,
    sum(readmitted_30d::int)                                    as readmissions,
    round(100.0 * avg(readmitted_30d::int), 2)                  as readmission_rate_pct,
    sum(ed_return_30d::int)                                     as ed_returns,
    round(100.0 * avg(any_acute_return_30d::int), 2)            as acute_return_rate_pct,
    round(avg(los_days), 2)                                     as avg_index_los_days,
    round(avg(stay_cost), 0)                                    as avg_index_cost,
    round(sum(coalesce(readmit_cost, 0)), 0)                    as total_readmission_cost
from long
group by grouping sets ((dimension, dimension_value, discharge_year), (dimension, dimension_value));
