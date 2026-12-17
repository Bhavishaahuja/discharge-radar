-- v_cost_per_encounter: cost of each encounter in the study period, split into what the payer
-- paid and what was left to the patient. Synthea costs are simulated claim amounts in USD.
create or replace view mart.v_cost_per_encounter as
select
    e.encounter_id, e.patient_id, e.encounter_class, e.encounter_date,
    year(e.encounter_date)                                 as encounter_year,
    e.hospital_id, e.hospital_name, e.payer_type, e.payer_name, e.age_group,
    e.reason_icd10_code, cw.condition_group,
    round(e.total_claim_cost, 2)                           as total_cost,
    round(e.payer_coverage, 2)                             as payer_paid,
    round(e.total_claim_cost - e.payer_coverage, 2)        as patient_paid,
    case when e.total_claim_cost > 0
         then round(e.payer_coverage / e.total_claim_cost, 4) end as payer_share
from mart.v_encounters e
left join ref.condition_crosswalk cw on cw.snomed_code = e.reason_snomed_code, ref.params p
where e.encounter_date >= p.study_start;
