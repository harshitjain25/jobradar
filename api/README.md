# API (Phase 3): FastAPI

Read-only endpoints for the dashboard, backed by the dbt tables in the `analytics` schema.

```bash
make api        # http://localhost:8000, interactive docs at http://localhost:8000/docs
```

| Endpoint | Returns |
|---|---|
| `GET /api/meta` | Role families with open-job counts, level choices, data freshness |
| `GET /api/overview` | Summary numbers for the current filters |
| `GET /api/skills?days=30` | Top skills in the last N days next to the N days before |
| `GET /api/skills/trend?skill=Python` | Monthly share of postings that mention one skill |
| `GET /api/salaries` | Pay percentiles by seniority |
| `GET /api/companies?sort=new_grad` | Companies ranked by new-grad friendly, sponsoring or open jobs |
| `GET /api/sponsorship` | Sponsorship counts and rate by role family |
| `GET /api/jobs?skill=Kafka` | Newest matching postings |

Filters shared by the job endpoints: `role_family`, `level` (a seniority or
`new_grad_friendly`), `us_only`, `visa`.

## Decisions worth knowing
- **Input is validated by type.** Filters are `Literal` types built from the same lists the
  extraction schema uses, so an unknown value gets a 422 before any SQL runs.
- **No user text in SQL.** Values are passed as query parameters. The only dynamic SQL pieces
  come from fixed lists in `queries.py`.
- **Plain `def` endpoints with a connection pool.** FastAPI runs them in a thread pool, so
  the blocking Postgres driver does not stall other requests.
- **Tests:** `tests/unit/test_api.py` needs no database; the smoke test calls every endpoint
  against real data.
