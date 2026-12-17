-- v_encounters: one row per encounter (all settings) from 2016 on, with the patient's age,
-- payer and facility at the time of the visit.
create or replace view mart.v_encounters as
with e as (
    select e.*, p.birth_date, p.sex,
           date_diff('year', p.birth_date, e.start_ts::date)
             - case when strftime(e.start_ts, '%m%d') < strftime(p.birth_date, '%m%d') then 1 else 0 end as age_at_encounter
    from raw.encounters e
    join mart.v_patients p using (patient_id)
    where e.start_ts >= date '2016-01-01'
)
select
    e.encounter_id,
    e.patient_id,
    e.encounter_class,                 -- inpatient, emergency, ambulatory, outpatient, wellness, urgentcare, snf, hospice, home, virtual
    e.encounter_code                   as encounter_snomed_code,
    e.encounter_description,
    e.start_ts,
    e.stop_ts,
    e.start_ts::date                   as encounter_date,
    e.reason_code                      as reason_snomed_code,
    e.reason_description,
    cw.icd10_code                      as reason_icd10_code,
    e.age_at_encounter,
    case when e.age_at_encounter < 18 then '0-17'
         when e.age_at_encounter < 45 then '18-44'
         when e.age_at_encounter < 65 then '45-64'
         when e.age_at_encounter < 75 then '65-74'
         when e.age_at_encounter < 85 then '75-84'
         else '85+' end                as age_group,
    e.sex,
    e.payer_id,
    py.payer_name,
    case py.payer_name when 'Medicare' then 'Medicare'
                       when 'Medicaid' then 'Medicaid'
                       when 'Dual Eligible' then 'Dual eligible'
                       when 'NO_INSURANCE' then 'Uninsured'
                       else 'Commercial' end as payer_type,
    e.organization_id                  as hospital_id,
    o.name                             as hospital_name,
    o.city                             as hospital_city,
    e.total_claim_cost,
    e.payer_coverage,
    e.source_run
from e
left join raw.payers py using (payer_id)
left join raw.organizations o using (organization_id)
left join ref.condition_crosswalk cw on cw.snomed_code = e.reason_code;
