-- A job must not list the same skill twice. Returns the offending rows (0 rows = pass).
select job_key, skill, count(*) as copies
from {{ ref('fct_job_skills') }}
group by 1, 2
having count(*) > 1
