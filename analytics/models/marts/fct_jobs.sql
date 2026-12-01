-- The main fact table: one row per job posting. The dashboard's filters run on this.
{{ config(indexes=[
    {'columns': ['job_key'], 'unique': True},
    {'columns': ['role_family', 'seniority']},
    {'columns': ['posted_at']},
]) }}

select
    job_key, company_id, company_name, ats, title, url, status,
    role_family, seniority, years_min, degree_min, visa_sponsorship, remote_policy,
    new_grad_friendly, countries, is_us,
    posted_at, posted_date, posted_month, first_seen_at, closed_at,
    salary_min_usd, salary_max_usd,
    (salary_min_usd + salary_max_usd) / 2 as salary_mid_usd,
    cardinality(required_skills)          as required_skill_count
from {{ ref('stg_jobs') }}
