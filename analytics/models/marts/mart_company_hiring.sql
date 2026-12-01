-- How much each company is hiring, and how open it is to new grads and to candidates who
-- need visa sponsorship. Open jobs only.
-- Grain: one row per company and role family, plus a role_family = 'all' row per company.
select
    company_id,
    company_name,
    ats,
    coalesce(role_family, 'all')                               as role_family,
    count(*)                                                   as open_jobs,
    count(*) filter (where new_grad_friendly)                  as new_grad_friendly_jobs,
    count(*) filter (where seniority = 'intern')               as intern_jobs,
    count(*) filter (where visa_sponsorship = 'yes')           as sponsors_jobs,
    count(*) filter (where visa_sponsorship = 'no')            as no_sponsorship_jobs,
    (percentile_cont(0.5) within group (order by salary_mid_usd))::int as median_salary_usd,
    count(salary_mid_usd)                                      as jobs_with_salary,
    max(posted_at)                                             as latest_posting_at
from {{ ref('fct_jobs') }}
where status = 'open'
group by grouping sets (
    (company_id, company_name, ats, role_family),
    (company_id, company_name, ats)
)
