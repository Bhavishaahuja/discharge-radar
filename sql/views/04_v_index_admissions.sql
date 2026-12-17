-- v_index_admissions: every inpatient stay with the rule that decides whether it can start a
-- 30-day readmission window. Rules follow the spirit of the CMS Hospital-Wide Readmission measure.
-- Filter is_index = true for the readmission denominator.
create or replace view mart.v_index_admissions as
with s as (
    select s.*,
           lead(admit_ts) over (partition by patient_id order by admit_ts) as next_admit_ts
    from mart.v_inpatient_stays s
), p as (select * from ref.params)
select
    s.*,
    case
        when s.age_at_admit < 18                                    then 'Under 18'
        when s.died_in_hospital                                     then 'Died during stay'
        when s.discharge_date < p.study_start                       then 'Before study period'
        when s.discharge_date > p.index_window_end                  then 'Less than 30 days of follow-up'
        when s.admission_type = 'psych_rehab'                       then 'Psychiatric / substance rehab'
        when s.admission_type = 'oncology_treatment'                then 'Cancer treatment stay'
        when s.admission_type = 'transplant'                        then 'Transplant'
        when s.next_admit_ts is not null
         and s.next_admit_ts < s.discharge_ts + interval 6 hour     then 'Transferred to another acute stay'
        else null end                                               as exclusion_reason
    , exclusion_reason is null                                      as is_index
from s, p;
