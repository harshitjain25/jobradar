# JobRadar

A personal job-search assistant. It collects real job postings every day from public company career boards, works out what each job actually needs, shows hiring trends, ranks jobs against your resume, prepares tailored applications, autofills the form (you always click **Submit**), and tracks every application.

## What it does

| Step | What happens | Where |
|---|---|---|
| 1. Collect | Fetches about 26,000 open postings from 127 public company job boards in under a minute. Reruns publish only what changed. | [ingestion/](ingestion/README.md) |
| 2. Understand | Claude extracts skills, level, pay, visa policy and more from each posting; each job is embedded for search. | [enrichment/](enrichment/README.md) |
| 3. Show the market | dbt builds tested tables; a dashboard shows top skills, pay by level, hiring companies and sponsorship rates. | [analytics/](analytics/README.md), [web/](web/README.md) |
| 4. Match | Ranks open jobs against your resume and explains each match: skills you have, skills you lack, level fit. | [agent/](agent/README.md) |
| 5. Prepare | Writes tailored bullets, a cover letter and answers for a saved job. Two independent checks flag any claim your resume does not support. | [agent/](agent/README.md) |
| 6. Fill | A Chrome extension fills the application form. **It never submits; you do.** | [extension/](extension/README.md) |
| 7. Track | A Kanban board records every status change as an event and shows response rates. | [web/](web/README.md) |

## Measured so far

| What | Result |
|---|---|
| Collection | 127 boards, about 26,000 postings per run, under a minute |
| Enrichment (full run) | 26,009 postings in 75 minutes for $15.34, which is **$0.59 per 1,000 jobs**; 2 failures, both passed on retry |
| Analytics build | 8 dbt models and 28 data tests in about 8 seconds |
| Matching | about 0.3 seconds per ranking, with no LLM call |
| Tailored package | about 25 seconds and $0.03, with every claim checked against the resume |
| Automated tests | 68 Python tests, 10 extension tests, 28 dbt data tests, all run in CI |

**Not measured or not done yet** (so nobody is misled):
- Extraction accuracy and match precision@10 need hand labels: `make eval-sample` / `make match-sample`.
- The Terraform passes `terraform validate` but has not been applied to an AWS account.
- The extension's rules are tested against sample forms and saved copies of real pages; it has
  not been run as a loaded extension on a live application page.
- No license has been chosen yet, so this is not yet open source in the legal sense.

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
  API -->|applications.events| K
```

## Repo layout

| Folder | What lives there |
|---|---|
| `ingestion/` | Board fetchers, change detection, Kafka producer, S3 writer |
| `enrichment/` | Kafka consumer: clean, dedupe, Claude extraction, embeddings, dead-letter topic |
| `analytics/` | dbt project: staging views, fact tables, marts, data tests |
| `agent/` | Resume parsing, matching, tailored packages, grounding checks, application tracking |
| `api/` | FastAPI backend for the dashboard and the extension |
| `web/` | Next.js dashboard: market, matches, apply queue, tracker, profile |
| `extension/` | Chrome extension (Manifest V3) that fills application forms |
| `evals/` | Scripts that measure extraction accuracy and match quality from hand labels |
| `common/` | Telemetry (OpenTelemetry) and the migration runner |
| `infra/` | docker-compose, SQL migrations, Docker images, Terraform, monitoring config |
| `docs/` | [Plan](docs/PLAN.md), [design decisions](docs/DESIGN.md), [resume bullets](docs/RESUME_BULLETS.md) |

## Prerequisites

- **Docker Desktop** — https://www.docker.com/products/docker-desktop/
- **uv** (Python package manager; also installs Python 3.12): `brew install uv`
- **Node 20+** for the dashboard and the extension
- A **Claude API key** (https://platform.claude.com) for enrichment, resume parsing and tailored packages

## Quickstart

```bash
cp .env.example .env   # then put your ANTHROPIC_API_KEY in it
make up                # Postgres+pgvector, Kafka, Kafka UI, SeaweedFS (S3)
make migrate           # create tables
make seed              # load the company list
make collect           # collect every board once -> S3 + Kafka + Postgres
make enrich ARGS="--max-messages 50"   # try 50 jobs first (about 3 cents)
make enrich ARGS="--max-cost 20"       # then everything, with a spending limit
make dbt               # build the analytics tables and run their data tests
make api               # API on http://localhost:8000 (keep it running)
make web               # dashboard on http://localhost:3000 (first time: cd web && npm install)
```
Then open the dashboard, upload your resume on the **Profile** page and look at **Matches**.
To fill forms, load the extension: see [extension/README.md](extension/README.md).

```bash
make test              # Python unit + smoke tests, extension tests
make obs-up            # optional monitoring: Grafana on http://localhost:3001
```

**Cost:** enriching every posting once costs about $15 with Claude Haiku; after that a daily
run only pays for new and changed postings (a few cents). A tailored package costs about $0.03.
**Privacy:** your resume, profile and applications stay in your local database. Only posting
text and your resume text are sent to the Claude API.

| Service | URL | Login |
|---|---|---|
| Kafka UI | http://localhost:8080 | — |
| S3 file browser (SeaweedFS) | http://localhost:8888 | — |
| S3 API | http://localhost:8333 | keys from `.env` |
| Postgres | `localhost:5433` | from `.env` |
| Grafana (after `make obs-up`) | http://localhost:3001 | — |

`make down` stops everything; `make nuke` also deletes the data volumes.

## Rules this project follows

- Only **public** job-board APIs, with polite rate limits. No scraping behind logins, no CAPTCHA bypassing.
- Generated application text never invents experience — every claim must trace back to the resume.
- The extension never submits an application on its own.
- Secrets live in `.env` (git-ignored) locally and AWS Secrets Manager in the cloud.

## Deploying to AWS
Terraform for ECS Fargate, RDS, S3, a scheduled daily run and a budget alert is in
[infra/terraform/](infra/terraform/README.md), with an honest cost table (about $80 a month if
left running, a few dollars for a one-day demo).
