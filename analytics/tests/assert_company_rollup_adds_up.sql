-- Each company's 'all' row must equal the sum of its role-family rows.
select company_id
from {{ ref('mart_company_hiring') }}
group by company_id
having sum(open_jobs) filter (where role_family = 'all')
    <> sum(open_jobs) filter (where role_family <> 'all')
