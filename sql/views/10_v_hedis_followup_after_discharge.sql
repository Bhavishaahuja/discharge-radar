-- v_hedis_followup_after_discharge: one row per index discharge with whether the patient was seen
-- in an outpatient setting within 7 and 30 days. Modeled on HEDIS Transitions of Care "patient
-- engagement after inpatient discharge" and the 7/30-day windows of HEDIS FUH.
--   Denominator: index admissions (v_index_admissions.is_index) for patients alive 30 days after
--                discharge and not readmitted on the day of discharge.
--   Numerator:   ambulatory, outpatient, wellness, virtual or home visit 1-7 (or 1-30) days after discharge,
--                and before any readmission.
create or replace view mart.v_hedis_followup_after_discharge as
with r as (select * from mart.v_readmissions_30d where not died_within_30d and coalesce(days_to_readmit, 99) > 0),
fu as (
    select r.stay_id,
           min(date_diff('day', r.discharge_date, e.encounter_date)) as days_to_first_followup
    from r
    join mart.v_encounters e
      on e.patient_id = r.patient_id
     and e.encounter_class in ('ambulatory', 'outpatient', 'wellness', 'virtual', 'home')
     and e.encounter_date >  r.discharge_date
     and e.encounter_date <= r.discharge_date + interval 30 day
     and (r.readmit_stay_id is null or e.encounter_date <= r.discharge_date + r.days_to_readmit * interval 1 day)
    group by 1
)
select
    r.stay_id, r.patient_id, r.discharge_date, r.discharge_year, r.hospital_name, r.service_line,
    r.condition_group, r.payer_type, r.age_group, r.readmitted_30d, r.days_to_readmit,
    fu.days_to_first_followup,
    coalesce(fu.days_to_first_followup <= 7,  false) as followup_7d,
    fu.days_to_first_followup is not null            as followup_30d
from r left join fu using (stay_id);
