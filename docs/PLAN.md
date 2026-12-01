# JobRadar — Build Plan

## Status (December 1, 2026)
| Phase | State | Still open |
|---|---|---|
| 0 Setup, 1 Ingestion | Done | The Cursor board now returns 404 and Shield AI returns no jobs; remove or fix them in the seed list |
| 2 Enrichment | Done, full run complete | Hand-label 100 postings for the accuracy number |
| 3 Analytics dashboard | Done | |
| 4 Resume matching | Done | Label matches for precision@10 |
| 5 Assisted apply | Done | Run the extension on a live application page; custom dropdowns are not filled |
| 6 Tracker and insights | Done | Gmail integration (stretch) not started |
| 7 AWS, CI/CD, observability | CI and local monitoring run; Terraform validates | `terraform apply` has not been run; no HTTPS or login for a deployed copy |
| 8 Polish | Docs, design notes and resume bullets written | Demo video, screenshots, license choice |
| Open-source track | `--max-cost`, contributor docs, CI | License, `config.yaml`, lite mode, Chrome Web Store |

## Context
Harshit (MS CS, Georgia State, graduating May 2027) needs one flagship resume project that works for SDE, AI/FDE and Data/Analyst roles. The resume already shows full-stack and Postgres work (CRDN), fintech APIs (Arihant), and healthcare AI (MedSift). It does **not** show AWS, streaming/Kafka, IaC/CI-CD, observability, or a measured RAG/agent system. JobRadar fills those gaps with a product he will use daily in his own job search.

**What JobRadar is:** a personal job-search assistant that
1. collects real job postings every day from company career boards,
2. extracts structured requirements (skills, seniority, salary, remote, visa sponsorship),
3. shows market trends on a dashboard,
4. ranks jobs against your resume and explains the gaps,
5. prepares a tailored application package (resume bullets, cover letter, common answers),
6. autofills the application form through a Chrome extension. **The user always clicks Submit.**
7. tracks every application and learns which kinds of jobs respond.

Assumptions (adjust as we go): about 10–15 hrs/week over roughly 10–12 weeks. Learn-by-building: I scaffold and explain, and Harshit writes the core logic in each phase so he can defend it in interviews.

## Tech stack (and why each piece is there)
| Layer | Choice | Interview talking point |
|---|---|---|
| Ingestion | Python workers on the **public** Greenhouse / Lever / Ashby job-board JSON APIs | Rate limiting, idempotency, incremental loads |
| Streaming | **Kafka** (KRaft, Docker locally) with topics `jobs.raw`, `jobs.enriched`, `applications.events` | Decoupling, replay, consumer groups, DLQ |
| Raw storage | **S3** (MinIO locally) holding raw JSON partitioned by date | Data lake, reprocessing history |
| AI extraction | Claude (Haiku for bulk extraction, Sonnet/Opus for tailoring) with Pydantic-validated structured output | LLM cost control, schema validation, eval accuracy |
| Database | **Postgres + pgvector** | Hybrid search, indexing, migrations |
| Analytics | **dbt** models into marts (skill demand, hiring velocity, salary bands) | Data modeling, tests, lineage |
| Backend | **FastAPI** | REST design, auth, background jobs |
| Frontend | **React / Next.js** with charts and a Kanban board | Full-stack UX |
| Agent / RAG | Tool-using agent: search jobs, read job, read resume, compute gap, draft materials | Grounding (no invented experience), evals |
| Extension | Chrome Manifest V3 extension that autofills Greenhouse/Lever forms | Content scripts, DOM mapping, human-in-the-loop |
| Infra | Docker Compose → **AWS** (ECS Fargate, RDS, S3, EventBridge schedules, Secrets Manager) via **Terraform** | IaC, cost tradeoffs |
| CI/CD | GitHub Actions: lint, tests, build images, `terraform plan` | Release pipeline |
| Observability | OpenTelemetry → Grafana (consumer lag, LLM latency/cost, pipeline freshness) | SLOs, debugging production |

Cost guardrails: run locally by default. In AWS use a single small ECS cluster and Kafka on one EC2 instance (or Confluent/Redpanda free tier) instead of MSK. Set a budget alarm at $25/month and add a `terraform destroy` script.

## Repo layout (monorepo)
```
jobradar/
  ingestion/        # board fetchers + Kafka producer + S3 writer
  enrichment/       # Kafka consumer: dedupe, LLM extraction, embeddings → Postgres
  api/              # FastAPI: jobs, matches, applications, resume, agent endpoints
  agent/            # matching + tailoring agent, prompts, guardrails
  evals/            # labeled datasets + scripts for extraction & matching quality
  analytics/        # dbt project
  web/              # Next.js dashboard, matches, apply queue, Kanban tracker
  extension/        # Chrome MV3 autofill extension
  infra/            # docker-compose.yml, terraform/
  .github/workflows/
```

## Phases (each ends with a working demo + resume bullet)

**Phase 0: Setup (week 1)**
Monorepo, docker-compose (Postgres+pgvector, Kafka, MinIO), pre-commit, pytest, and a README with an architecture diagram. Seed list of about 300 companies with their board slugs.

**Phase 1: Ingestion (weeks 1–2)**
Fetchers for Greenhouse/Lever/Ashby that respect rate limits, plus a content hash for change detection. Raw JSON goes to S3/MinIO and each new or changed posting goes to `jobs.raw`. Runs on a schedule.
*Done when:* a daily run lands about 20k postings and a rerun produces no duplicates.

**Phase 2: Enrichment + database (weeks 2–4)**
A Kafka consumer group strips HTML, dedupes, runs LLM structured extraction (skills, years, seniority, salary, location/remote, visa sponsorship, degree), embeds the text, and upserts into Postgres. Failed messages go to a DLQ topic.
*Eval:* hand-label 100 postings and measure field-level accuracy. Iterate prompts and track cost per 1k jobs.

**Phase 3: Analytics dashboard (weeks 4–5)**
dbt marts (skill demand over time, new-grad-friendly companies, sponsorship rates, salary by role/location) feeding a Next.js dashboard with filters.
*Done when:* a page can answer "What are the top 20 skills for new-grad data engineer jobs this month vs last?"

**Phase 4: Resume matching (weeks 5–6)**
Upload resume (PDF), parse it into structured skills/experience, and embed it. Hybrid ranking = vector similarity + skill overlap + filters (visa, location, seniority). Each match gets a "why you match / what's missing" explanation.
*Eval:* label 50 jobs as good/bad fit and report precision@10.

**Phase 5: Assisted apply (weeks 6–8)**
- Apply queue: star jobs and generate a package for each: tailored bullets, cover letter, and answers to common questions.
- **Grounding guardrail:** every generated claim must map to a source line in the resume. A checker flags unsupported claims before you see the draft.
- Profile store for standard answers (work authorization, sponsorship, start date, links).
- Chrome extension detects Greenhouse/Lever application pages, pulls the package from the API, and autofills fields and the resume upload. **It never auto-submits.**

**Phase 6: Application tracker + insights (weeks 8–9)**
Kanban (Saved → Applied → Interview → Offer/Rejected). Clicking Submit in the extension logs the application, and status changes emit `applications.events`. Follow-up reminders after 10 days. Insights such as response rate by company size, role or skill. *Stretch:* Gmail read-only integration to auto-update statuses.

**Phase 7: AWS + CI/CD + observability (weeks 9–11)**
Terraform for VPC, ECS services, RDS, S3, EventBridge schedules and Secrets Manager. GitHub Actions to test, build, push to ECR and deploy. OpenTelemetry tracing plus Grafana panels for consumer lag, data freshness, and LLM latency and cost. Basic auth (Cognito or Supabase Auth).

**Phase 8: Polish for interviews (week 12)**
README with the architecture diagram, a 2-minute demo video, eval results, a cost breakdown and design-decision notes ("why Kafka vs SQS", "why hybrid search"). Final resume bullets for each resume variant.

## Open-source launch track
Goal: anyone can install JobRadar on their own computer and use it for their own job search, with their own API key and their data kept local. Some of these decisions shape the design, so this track runs **alongside** the phases instead of waiting until the end.

**Now (during Phases 2–3), cheap to do early**
- License: Apache-2.0 (permissive, with patent protection) or MIT. Add `LICENSE`.
- Every user setting comes from config, never code: API key, model, company list, roles, locations, visa needs (`config.yaml` plus `.env`).
- The company list is a user-editable file. Ship the validated 127-board seed as the default.
- Show the cost up front: print an estimate before any LLM run (jobs × measured cost per 1k) and add a `--max-cost` limit.

**Lite mode (after Phase 4)**
- **Full mode** (today): Kafka + S3 + Postgres. Scalable; this is the interview story.
- **Lite mode**: Postgres only. The collector calls the enrichment step directly and there is no Kafka or S3. One `docker compose up`, about 1 GB of RAM.
- Both modes share the same normalize / extract / store code, and only the transport differs. Tests run against both.

**Trust and safety (Phase 5, required before any public release)**
- Never auto-submit. The extension only fills fields, and the user clicks Submit.
- The grounding check is always on: generated text must trace back to the user's resume.
- Privacy: resumes, applications and the tracker stay local. Only job text and the user's own resume go to the LLM provider. Document this plainly.
- Public job-board APIs only, polite rate limits, and an identifying User-Agent. No login scraping and no CAPTCHA bypassing.

**Release readiness (Phase 8)**
- Docs:
  - a 5-minute quickstart
  - a demo video and screenshots
  - an architecture page
  - an FAQ covering cost, privacy and supported job boards
- Community:
  - `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`
  - issue and pull-request templates
  - "good first issue" labels, e.g. "add a new ATS"
- GitHub Actions:
  - lint, unit tests and a lite-mode end-to-end test on every pull request
  - tagged releases with a changelog
  - versioned Docker images published to GHCR
- Chrome extension: publish to the Chrome Web Store, with a privacy policy and the minimum permissions.
- Launch posts: Show HN, r/cscareerquestions, LinkedIn. Track GitHub stars and installs for the resume.

**Done when:** a stranger with Docker and an API key can follow the README from zero to ranked matches in under 15 minutes, and CI shows that.

## Rules we'll follow
- Only public job-board APIs, with polite rate limits. No scraping behind logins and no CAPTCHA bypassing.
- Generated application text never invents experience (enforced by the grounding check).
- Secrets are kept in `.env` locally and Secrets Manager in AWS, and are never committed.

## Verification (per phase)
- `docker compose up` brings up the whole stack locally, and `pytest` passes for each service.
- Ingestion: row counts match API counts, and a rerun is idempotent.
- Enrichment: the eval script prints field accuracy and cost, and DLQ size stays near 0.
- Dashboard and matching: manual check in the browser, plus precision@10 from the eval script.
- Extension: load it unpacked in Chrome and autofill a real Greenhouse form without submitting.
- AWS: `terraform plan` is clean in CI, the deployed URL works, and Grafana shows lag and freshness.

## First step after approval
Create the `jobradar/` repo in a folder Harshit chooses (for example `~/Desktop/jobradar`), then do Phase 0 (scaffold + docker-compose + company seed list).
