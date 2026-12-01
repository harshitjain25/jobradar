-- A skill cannot appear in more than 100% of a month's postings.
select *
from {{ ref('mart_skill_demand_monthly') }}
where share_of_jobs <= 0 or share_of_jobs > 1
