-- Pay ranges (US dollars per year) by role family and seniority, from open US postings
-- that state a salary. Includes a role_family = 'all' roll-up.
-- Groups with fewer than 5 postings are left out: a percentile of 2 jobs means nothing.
select
    coalesce(role_family, 'all')                                            as role_family,
    seniority,
    count(*)                                                                as jobs,
    (percentile_cont(0.25) within group (order by salary_mid_usd))::int     as p25_usd,
    (percentile_cont(0.50) within group (order by salary_mid_usd))::int     as p50_usd,
    (percentile_cont(0.75) within group (order by salary_mid_usd))::int     as p75_usd
from {{ ref('fct_jobs') }}
where status = 'open' and salary_mid_usd is not null and is_us
group by grouping sets ((role_family, seniority), (seniority))
having count(*) >= 5
