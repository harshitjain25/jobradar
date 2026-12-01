# JobRadar

A personal job-search assistant. It collects real job postings every day from public company career boards, works out what each job actually needs, shows hiring trends, ranks jobs against your resume, prepares tailored applications, autofills the form (you always click **Submit**), and tracks every application.

> Status: **Phase 1 done: job collector.** 127 boards, about 26.6k live postings, collected in about 20s. Reruns publish only what changed. **Phase 2: AI enrichment.** About 26,000 postings extracted and embedded in 75 minutes for $15.34 ($0.59 per 1k jobs); the hand-labeled accuracy eval is still to do. **Phase 3: analytics dashboard.** dbt builds tested tables (8 models, 28 data tests), FastAPI serves them, and a Next.js page shows top skills, pay, hiring companies and visa sponsorship with filters. **Phases 4 to 6: matching, assisted apply, tracker.** Upload a resume and open jobs are ranked against it with an explanation. For a saved job, Claude writes a tailored package and two grounding checks flag any claim your resume does not support. A Kanban tracker records every status change as an event. See [docs/PLAN.md](docs/PLAN.md) for the roadmap, [ingestion/README.md](ingestion/README.md) for the collector [enrichment/README.md](enrichment/README.md) for the enrichment worker, and [analytics/](analytics/README.md), [api/](api/README.md) and [web/](web/README.md) for the dashboard, and [agent/](agent/README.md) for matching and applications.

## Architecture

```mermaid
flowchart LR
  A[Greenhouse / Lever / Ashby<br/>public job-board APIs] -->|scheduled fetch| B[ingestion]
  B -->|raw JSON| S3[(S3 / SeaweedFS<br/>data lake)]
  B -->|jobs.raw| K{{Kafka}}
  K --> C[enrichment<br/>dedupe + LLM extraction + embeddings]
  C -->|jobs.enriched| K
  C --> P[(Postgres + pgvector)]
  P --> D[dbt marts]
  P --> API[FastAPI]
  D --> API
  API --> W[Next.js dashboard<br/>matches · apply queue · tracker]
  API --> X[Chrome extension<br/>autofill, human submits]
  X -->|applications.events| K
```

## Repo layout

| Folder | What lives there | Phase |
|---|---|---|
| `infra/` | docker-compose, Postgres init, later Terraform | 0, 7 |
| `ingestion/` | board fetchers, company seed list, Kafka producer | 0–1 |
| `enrichment/` | Kafka consumer: clean, dedupe, LLM extraction, embeddings | 2 |
| `analytics/` | dbt project | 3 |
| `api/` | FastAPI backend | 3–6 |
| `agent/` | matching + tailoring agent, grounding guardrail | 4–5 |
| `evals/` | labeled data + scripts measuring extraction and matching quality | 2, 4 |
| `web/` | Next.js frontend | 3–6 |
| `extension/` | Chrome MV3 autofill extension | 5 |

## Prerequisites

- **Docker Desktop** — https://www.docker.com/products/docker-desktop/
- **uv** (Python package manager; also installs Python 3.12): `brew install uv`
- Node 20+ (for `web/` and `extension/` later)

## Quickstart

```bash
cp .env.example .env
make up          # Postgres+pgvector, Kafka, Kafka UI, SeaweedFS (S3)
make migrate     # create tables
make seed        # load the company list
make collect     # collect every board once -> S3 + Kafka + Postgres
make enrich      # AI-enrich new postings from Kafka -> Postgres (needs ANTHROPIC_API_KEY)
make dbt         # build the analytics tables and run their data tests
make api         # API on http://localhost:8000 (keep it running)
make web         # dashboard on http://localhost:3000 (first time: cd web && npm install)
make test        # unit + smoke tests
```

| Service | URL | Login |
|---|---|---|
| Kafka UI | http://localhost:8080 | — |
| S3 file browser (SeaweedFS) | http://localhost:8888 | — |
| S3 API | http://localhost:8333 | keys from `.env` |
| Postgres | `localhost:5433` | from `.env` |

`make down` stops everything; `make nuke` also deletes the data volumes.

## Rules this project follows

- Only **public** job-board APIs, with polite rate limits. No scraping behind logins, no CAPTCHA bypassing.
- Generated application text never invents experience — every claim must trace back to the resume.
- The extension never submits an application on its own.
- Secrets live in `.env` (git-ignored) locally and AWS Secrets Manager in the cloud.
