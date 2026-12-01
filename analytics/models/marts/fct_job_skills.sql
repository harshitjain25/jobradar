-- One row per job and skill, with the job's filter columns copied in so that
-- "top skills for <any filter>" is a single indexed GROUP BY with no join.
{{ config(indexes=[
    {'columns': ['role_family', 'seniority']},
    {'columns': ['skill']},
    {'columns': ['posted_at']},
]) }}

select
    s.job_key,
    s.skill,
    s.is_required,
    j.role_family,
    j.seniority,
    j.new_grad_friendly,
    j.visa_sponsorship,
    j.remote_policy,
    j.is_us,
    j.status,
    j.posted_at,
    j.posted_month
from {{ ref('stg_job_skills') }} s
join {{ ref('fct_jobs') }} j using (job_key)
