-- v_quality_measure_summary: the two HEDIS-style measures as numerator / denominator / rate,
-- by measurement year and payer type. payer_type = 'All' rows give the overall rate.
create or replace view mart.v_quality_measure_summary as
with a1c as (
    select measurement_year, coalesce(payer_type, 'All') as payer_type,
           count(*) as denominator,
           sum(a1c_tested::int) as tested, sum(a1c_controlled_lt8::int) as controlled, sum(a1c_poor_control_gt9::int) as poor
    from mart.v_hedis_a1c_testing group by grouping sets ((measurement_year, payer_type), (measurement_year))
),
fu as (
    select discharge_year as measurement_year, coalesce(payer_type, 'All') as payer_type,
           count(*) as denominator, sum(followup_7d::int) as f7, sum(followup_30d::int) as f30
    from mart.v_hedis_followup_after_discharge group by grouping sets ((discharge_year, payer_type), (discharge_year))
),
m as (
select 'Diabetes: HbA1c tested' as measure, 'higher is better' as direction, measurement_year, payer_type, denominator, tested as numerator from a1c
union all select 'Diabetes: HbA1c < 8.0% (controlled)', 'higher is better', measurement_year, payer_type, denominator, controlled from a1c
union all select 'Diabetes: HbA1c > 9.0% or untested (poor control)', 'lower is better', measurement_year, payer_type, denominator, poor from a1c
union all select 'Follow-up within 7 days of discharge', 'higher is better', measurement_year, payer_type, denominator, f7 from fu
union all select 'Follow-up within 30 days of discharge', 'higher is better', measurement_year, payer_type, denominator, f30 from fu
)
select m.*, round(100.0 * numerator / nullif(denominator, 0), 2) as rate_pct from m;
