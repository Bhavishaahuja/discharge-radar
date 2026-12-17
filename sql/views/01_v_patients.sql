-- v_patients: one row per synthetic patient, de-identified.
-- Names, SSN, street address and ZIP stay in raw.patients and are never exposed.
create schema if not exists mart;
create or replace view mart.v_patients as
select
    patient_id,
    birth_date,
    year(birth_date)                                   as birth_year,
    death_date,
    case sex when 'M' then 'Male' when 'F' then 'Female' else 'Unknown' end as sex,
    race,
    ethnicity,
    county,
    case when income <  30000 then '<$30k'
         when income <  60000 then '$30-60k'
         when income < 100000 then '$60-100k'
         else '$100k+' end                             as income_band,
    source_run
from raw.patients;
