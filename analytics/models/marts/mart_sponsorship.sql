-- Visa sponsorship by role family (open jobs). Most postings say nothing, so the useful
-- number is the rate among postings that state a policy either way.
select
    role_family,
    count(*)                                              as open_jobs,
    count(*) filter (where visa_sponsorship = 'yes')      as sponsors,
    count(*) filter (where visa_sponsorship = 'no')       as no_sponsorship,
    count(*) filter (where visa_sponsorship = 'unspecified') as not_stated,
    round(
        count(*) filter (where visa_sponsorship = 'yes')::numeric
        / nullif(count(*) filter (where visa_sponsorship in ('yes', 'no')), 0), 4
    )                                                     as sponsor_rate_when_stated
from {{ ref('fct_jobs') }}
where status = 'open'
group by 1
