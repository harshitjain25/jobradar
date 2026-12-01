-- Skill demand over time: how many postings from each month ask for each skill.
-- Note: we only see postings that were still open when we first collected them, so older
-- months are undercounted. Compare shares (share_of_jobs), not raw counts, across months.
with month_totals as (
    select posted_month, role_family, count(*) as jobs_in_month
    from {{ ref('fct_jobs') }}
    group by 1, 2
),

skill_counts as (
    select
        posted_month,
        role_family,
        skill,
        count(*) filter (where is_required)      as required_jobs,
        count(*)                                 as mentioned_jobs
    from {{ ref('fct_job_skills') }}
    group by 1, 2, 3
)

select
    s.posted_month,
    s.role_family,
    s.skill,
    s.required_jobs,
    s.mentioned_jobs,
    t.jobs_in_month,
    round(s.mentioned_jobs::numeric / t.jobs_in_month, 4) as share_of_jobs
from skill_counts s
join month_totals t using (posted_month, role_family)
