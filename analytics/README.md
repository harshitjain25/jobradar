# Analytics (Phase 3): dbt

dbt turns the raw `core.jobs` table into small, tested tables in the `analytics` schema that
the dashboard reads. The heavy work (joins, percentiles, roll-ups) runs once per build, not on
every page load.

```bash
make dbt                          # build every model, then run every data test
make dbt ARGS="--select fct_jobs+"   # one model and everything that depends on it
```

## Models

```
core.jobs ─┐
           ├─► stg_jobs ──────► fct_jobs ──┬─► mart_company_hiring
core.companies                    │        ├─► mart_salary_bands
           └─► stg_job_skills ──► fct_job_skills ─► mart_skill_demand_monthly
                                           └─► mart_sponsorship
```

| Model | One row per | Used for |
|---|---|---|
| `stg_jobs` (view) | job | Cleanup: company name joined in, salaries converted to US dollars per year |
| `stg_job_skills` (view) | job and skill | The two skill arrays turned into rows |
| `fct_jobs` | job | Summary tiles, job list, every filter |
| `fct_job_skills` | job and skill | "Top skills for any filter" as one indexed `GROUP BY` |
| `mart_skill_demand_monthly` | month, role family, skill | Skill trend line |
| `mart_salary_bands` | role family and seniority | 25th / 50th / 75th percentile pay |
| `mart_company_hiring` | company and role family | New-grad friendly and sponsoring companies |
| `mart_sponsorship` | role family | Sponsorship rate |

## Tests (28)
- Built-in: `unique`, `not_null`, `accepted_values` on every enum, and `relationships`
  (every job points at a real company, every skill row at a real job).
- Custom SQL in `tests/`: no skill listed twice for a job, salary minimum never above the
  maximum, shares between 0 and 1, each company's "all roles" row equals the sum of its parts.

## Decisions worth knowing
| Decision | Why |
|---|---|
| **Staging views, mart tables** | Staging is cheap cleanup and should always be fresh. Marts are read on every page load, so they are stored and indexed. |
| **Filter columns copied into `fct_job_skills`** | The skills chart filters by role, level and country. With the columns on the row there is no join at query time. |
| **Shares, not counts, across time** | We only see postings that were still open when collected, so older months have fewer rows. The share of that month's postings is comparable; the raw count is not. |
| **Salaries only in USD** | No exchange rates are loaded. Hourly and monthly pay is scaled to a year, and values outside $15K to $1.5M are treated as typos and dropped. |
| **Groups under 5 postings are hidden** in salary bands | A percentile of two postings is noise. |
| **`role_family = 'all'` roll-up rows** (`GROUPING SETS`) | The dashboard's "All roles" view reads the same table with the same query. |

Connection settings come from the project's `.env` through `profiles.yml`.
