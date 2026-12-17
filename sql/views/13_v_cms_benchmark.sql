-- v_cms_benchmark: our cohort's 30-day readmission rate next to real hospitals' rates from
-- CMS Care Compare (Hospital Readmissions Reduction Program), for the condition cohorts CMS publishes.
-- CMS figures are risk-standardized "predicted" rates for Medicare fee-for-service patients 65+,
-- so the like-for-like comparison is our 65+ column. Ours are crude (not risk-adjusted).
create or replace view mart.v_cms_benchmark as
with cms as (
    select measure_name,
           count(*)                                                        as cms_hospitals_reporting,
           round(median(predicted_rate_pct), 2)                            as cms_national_median_pct,
           round(quantile_cont(predicted_rate_pct, 0.10), 2)               as cms_national_p10_pct,
           round(quantile_cont(predicted_rate_pct, 0.90), 2)               as cms_national_p90_pct,
           round(median(predicted_rate_pct) filter (where state = 'IL'), 2) as cms_illinois_median_pct,
           count(*) filter (where state = 'IL')                            as cms_illinois_hospitals,
           any_value(period_start)                                         as cms_period_start,
           any_value(period_end)                                           as cms_period_end
    from cms.hrrp where predicted_rate_pct is not null
    group by 1
),
ours as (
    select cms_measure as measure_name,
           string_agg(distinct condition_group, ', ')                      as our_condition_groups,
           count(*)                                                        as our_index_admissions,
           round(100.0 * avg(readmitted_30d::int), 2)                      as our_rate_pct,
           count(*) filter (where age_at_admit >= 65)                      as our_index_admissions_65plus,
           round(100.0 * avg(readmitted_30d::int) filter (where age_at_admit >= 65), 2) as our_rate_65plus_pct
    from mart.v_readmissions_30d where cms_measure is not null
    group by 1
)
select
    m.measure_name,
    case m.measure_name when 'READM-30-AMI-HRRP' then 'Heart attack (AMI)'
                        when 'READM-30-HF-HRRP' then 'Heart failure'
                        when 'READM-30-PN-HRRP' then 'Pneumonia'
                        when 'READM-30-COPD-HRRP' then 'COPD'
                        when 'READM-30-CABG-HRRP' then 'Coronary bypass surgery (CABG)'
                        when 'READM-30-HIP-KNEE-HRRP' then 'Hip/knee replacement' end as measure_label,
    o.our_condition_groups, o.our_index_admissions, o.our_rate_pct,
    o.our_index_admissions_65plus, o.our_rate_65plus_pct,
    c.cms_national_median_pct, c.cms_national_p10_pct, c.cms_national_p90_pct,
    c.cms_illinois_median_pct, c.cms_illinois_hospitals, c.cms_hospitals_reporting,
    round(o.our_rate_65plus_pct - c.cms_national_median_pct, 2)    as gap_vs_national_pts,
    (select round(100.0 * avg((h.predicted_rate_pct < o.our_rate_65plus_pct)::int), 1)
       from cms.hrrp h where h.measure_name = m.measure_name and h.predicted_rate_pct is not null)
                                                                      as pct_of_cms_hospitals_below_us,
    c.cms_period_start, c.cms_period_end
from (select measure_name from cms union select measure_name from ours) m
left join cms c using (measure_name)
left join ours o using (measure_name);
