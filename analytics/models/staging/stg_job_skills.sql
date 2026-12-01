-- "Explode" the two skill arrays: one row per job and skill.
with exploded as (
    select job_key, skill, true as is_required
    from {{ ref('stg_jobs') }}, unnest(required_skills) as skill
    union all
    select job_key, skill, false as is_required
    from {{ ref('stg_jobs') }}, unnest(preferred_skills) as skill
)

select
    job_key,
    skill,
    bool_or(is_required) as is_required   -- listed in both lists -> required wins
from exploded
group by job_key, skill
