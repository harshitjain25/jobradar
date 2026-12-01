-- One row per job, cleaned up for analysis.
-- Salaries are made comparable: US dollars per year. Other currencies are left out of the
-- salary numbers (no exchange rates here), and hourly/monthly pay is scaled to a year.
with jobs as (
    select * from {{ source('core', 'jobs') }}
),

companies as (
    select id, name, ats from {{ source('core', 'companies') }}
),

salaries as (
    select
        job_key,
        case salary_period when 'hour' then 2080 when 'month' then 12 else 1 end as per_year
    from jobs
    where salary_currency = 'USD' and salary_min is not null
)

select
    j.job_key,
    j.company_id,
    c.name                                          as company_name,
    c.ats,
    j.title,
    j.url,
    j.status,
    j.role_family,
    j.seniority,
    j.years_min,
    j.degree_min,
    j.visa_sponsorship,
    j.remote_policy,
    j.new_grad_friendly,
    j.countries,
    'US' = any(j.countries)                         as is_us,
    j.required_skills,
    j.preferred_skills,
    j.posted_at,
    j.posted_at::date                               as posted_date,
    date_trunc('month', j.posted_at)::date          as posted_month,
    j.first_seen_at,
    j.closed_at,
    -- keep only believable yearly figures; a typo like "$150" or "$15,000,000" is dropped
    case when j.salary_min * s.per_year between 15000 and 1500000
         then (j.salary_min * s.per_year)::int end                          as salary_min_usd,
    case when coalesce(j.salary_max, j.salary_min) * s.per_year between 15000 and 1500000
         then (coalesce(j.salary_max, j.salary_min) * s.per_year)::int end  as salary_max_usd
from jobs j
join companies c on c.id = j.company_id
left join salaries s on s.job_key = j.job_key
