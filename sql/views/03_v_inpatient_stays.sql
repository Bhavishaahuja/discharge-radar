-- v_inpatient_stays: one row per inpatient stay, classified for readmission logic.
-- admission_type comes from the crosswalk (reason diagnosis); an ICU or isolation admission
-- is always treated as acute, whatever the diagnosis.
-- Dental visits are not hospital stays: Synthea v4 files some of them under the inpatient class, so
-- any inpatient encounter with a dental (CDT) procedure or a dental reason is left out.
create or replace view mart.v_inpatient_stays as
select
    e.encounter_id                                   as stay_id,
    e.patient_id,
    e.start_ts                                       as admit_ts,
    e.stop_ts                                        as discharge_ts,
    e.start_ts::date                                 as admit_date,
    e.stop_ts::date                                  as discharge_date,
    date_trunc('month', e.stop_ts)::date             as discharge_month,
    year(e.stop_ts)                                  as discharge_year,
    date_diff('day', e.start_ts::date, e.stop_ts::date)          as los_days,     -- CMS convention: discharge date minus admit date
    round(date_diff('minute', e.start_ts, e.stop_ts) / 1440.0, 2) as los_days_exact,
    e.age_at_encounter                               as age_at_admit,
    e.age_group,
    e.sex,
    e.payer_name,
    e.payer_type,
    e.hospital_id,
    e.hospital_name,
    e.reason_snomed_code                             as principal_dx_snomed,
    e.reason_description                             as principal_dx_description,
    cw.icd10_code                                    as principal_dx_icd10,
    coalesce(cw.condition_group, 'Unspecified')      as condition_group,
    coalesce(cw.service_line, 'Internal Medicine')   as service_line,
    cw.cms_measure,
    e.encounter_description                          as admission_source,
    e.encounter_description ilike '%intensive care%' as icu_flag,
    case when e.encounter_description ilike '%intensive care%'
           or e.encounter_description ilike '%isolation%' then 'acute'
         else coalesce(cw.admission_type, 'acute') end as admission_type,
    case when e.encounter_description ilike '%intensive care%'
           or e.encounter_description ilike '%isolation%' then false
         else coalesce(cw.admission_type, 'acute') in
              ('planned_procedure', 'oncology_treatment', 'transplant', 'psych_rehab') end as is_planned,
    p.death_date is not null and p.death_date between e.start_ts::date and e.stop_ts::date as died_in_hospital,
    p.death_date,
    e.total_claim_cost                               as stay_cost,
    e.payer_coverage                                 as stay_payer_paid,
    e.source_run
from mart.v_encounters e
join mart.v_patients p using (patient_id)
left join ref.condition_crosswalk cw on cw.snomed_code = e.reason_snomed_code
where e.encounter_class = 'inpatient'
  and coalesce(cw.admission_type, '') <> 'dental'
  and not exists (select 1 from raw.procedures pr where pr.encounter_id = e.encounter_id and pr.code_system = 'CDT');
