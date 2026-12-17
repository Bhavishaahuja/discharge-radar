-- v_readmissions_30d: one row per index admission (is_index = true) with its 30-day outcome.
-- Readmission = any UNPLANNED inpatient stay at any hospital that starts within 30 days of discharge.
-- Planned stays (staged surgery, chemotherapy, transplant, rehab) are not counted, as in the CMS
-- Planned Readmission Algorithm. ED visits that did not lead to admission are tracked separately.
create or replace view mart.v_readmissions_30d as
with idx as (select * from mart.v_index_admissions where is_index),
nxt as (
    select i.stay_id,
           r.stay_id            as readmit_stay_id,
           r.admit_ts           as readmit_ts,
           r.condition_group    as readmit_condition_group,
           r.stay_cost          as readmit_cost,
           row_number() over (partition by i.stay_id order by r.admit_ts) as rn
    from idx i
    join mart.v_inpatient_stays r
      on r.patient_id = i.patient_id
     and r.admit_ts >  i.discharge_ts
     and r.admit_ts <= i.discharge_ts + interval 30 day
     and not r.is_planned
),
ed as (
    select i.stay_id, count(*) as ed_visits_30d
    from idx i
    join mart.v_encounters e
      on e.patient_id = i.patient_id and e.encounter_class = 'emergency'
     and e.start_ts > i.discharge_ts and e.start_ts <= i.discharge_ts + interval 30 day
    group by 1
)
select
    i.stay_id, i.patient_id, i.hospital_id, i.hospital_name, i.admit_date, i.discharge_date,
    i.discharge_month, i.discharge_year, i.los_days, i.age_at_admit, i.age_group, i.sex,
    i.payer_type, i.payer_name, i.condition_group, i.service_line, i.cms_measure,
    i.principal_dx_icd10, i.icu_flag, i.stay_cost,
    n.readmit_stay_id is not null                                   as readmitted_30d,
    n.readmit_stay_id,
    date_diff('day', i.discharge_date, n.readmit_ts::date)          as days_to_readmit,
    n.readmit_condition_group,
    n.readmit_condition_group = i.condition_group                   as readmit_same_condition,
    n.readmit_cost,
    coalesce(ed.ed_visits_30d, 0) > 0                               as ed_return_30d,
    (n.readmit_stay_id is not null or coalesce(ed.ed_visits_30d, 0) > 0) as any_acute_return_30d,
    i.death_date is not null
      and i.death_date <= i.discharge_date + interval 30 day        as died_within_30d
from idx i
left join nxt n on n.stay_id = i.stay_id and n.rn = 1
left join ed on ed.stay_id = i.stay_id;
