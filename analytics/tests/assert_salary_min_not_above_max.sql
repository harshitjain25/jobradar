-- Salary ranges must be the right way round.
select job_key, salary_min_usd, salary_max_usd
from {{ ref('fct_jobs') }}
where salary_min_usd > salary_max_usd
