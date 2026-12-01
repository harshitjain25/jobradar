# Resume bullets

Every number below was measured in this repository on real data. Two rules:

- **Use only what is true today.** Bullets marked ⚠ contain a blank: fill it in after you run
  the step named beside it, or leave the bullet out.
- **"Defined" is not "deployed".** The AWS setup is written and validated but has not been
  applied. Say "defined in Terraform" until you have run `terraform apply`; then you can say
  "deployed".

## Software engineering
- Built JobRadar, an event-driven job-search platform that collects about 26,000 live postings
  from 127 company job boards per run through Kafka into S3 and PostgreSQL, with at-least-once
  delivery and idempotent consumers so a crash re-sends work but never loses or duplicates it.
- Designed a transactional outbox so application status changes and their Kafka events cannot
  disagree, and a dead-letter topic that isolates bad messages without stopping the pipeline.
- Shipped a FastAPI backend and a Next.js dashboard (market trends, resume matches, apply queue,
  Kanban tracker) plus a Manifest V3 Chrome extension that fills Greenhouse and Lever forms and
  by design never submits.
- Set up CI on GitHub Actions running 68 Python tests, 10 extension tests, 28 dbt data tests,
  Docker builds and Terraform validation on every push.
- Defined the AWS deployment in Terraform (ECS Fargate, RDS, S3, EventBridge schedules, Secrets
  Manager) with a cost-driven design: no NAT gateway, Kafka on one EC2 instance instead of MSK.

## AI / forward-deployed
- Extracted structured requirements (skills, level, pay, visa policy) from 26,009 job postings
  with Claude and schema-validated outputs for $15.34, or $0.59 per 1,000 jobs, with a failure
  rate of 2 in 26,011.
- ⚠ Measured extraction accuracy of ___% across 10 fields on 100 hand-labeled postings
  (`make eval-sample`, then `make eval-score`).
- Built a grounding guardrail for generated application text: every claim cites resume lines,
  a deterministic checker verifies numbers and technologies against them, and a second model
  flags meaning changes, so unsupported claims are surfaced before the user sees a draft.
- Built hybrid resume-to-job matching (pgvector similarity, skill coverage, level fit) that
  ranks 26,000 jobs in about 0.3 seconds and explains each match without an LLM call.
- ⚠ Reached precision@10 of ___% against a ___% baseline on hand-labeled matches
  (`make match-sample`, then `make match-score`).

## Data / analytics
- Modeled job-market data in dbt (staging views, fact tables, 4 marts) with 28 data tests, and
  served skill demand, pay percentiles and visa-sponsorship rates to a filterable dashboard.
- Tracked LLM cost, latency and failures per call in PostgreSQL and exported pipeline health
  (consumer lag, data freshness, spend) through OpenTelemetry to Prometheus and Grafana.
- Handled survivorship bias in posting data by comparing each month's share of postings instead
  of raw counts, and flagged small samples in the dashboard.

## One-line version
JobRadar: Kafka pipeline that collects and AI-enriches 26,000 job postings for $0.59 per 1,000,
matches them to a resume, and prepares grounded applications that a browser extension fills in.

## Things an interviewer may ask (answers in [DESIGN.md](DESIGN.md))
Why Kafka and not SQS? · How do you avoid duplicates? · How do you know the extraction is
accurate? · How do you stop the model inventing experience? · Why hybrid search? · What does
it cost to run? · What would you monitor?
