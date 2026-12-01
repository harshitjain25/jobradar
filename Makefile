COMPOSE = docker compose --env-file .env -f infra/docker-compose.yml

.PHONY: images tf-check obs-up obs-down up down nuke ps logs psql migrate seed collect enrich eval-sample eval-score match-sample match-score dbt api web test test-unit validate-seeds

up:            ## Start the local stack
	$(COMPOSE) up -d
	$(COMPOSE) ps

down:          ## Stop containers, keep data
	$(COMPOSE) down

nuke:          ## Stop containers AND delete all data volumes
	$(COMPOSE) down -v

obs-up:        ## Start monitoring: Grafana :3001, Prometheus :9090, Jaeger :16686
	$(COMPOSE) --profile obs up -d
	@echo "Now add OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 to .env and restart the API/worker"

obs-down:      ## Stop the monitoring containers
	$(COMPOSE) --profile obs stop otel-collector prometheus kafka-exporter jaeger grafana

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f --tail=100

psql:          ## Open a SQL shell in Postgres
	$(COMPOSE) exec postgres sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

migrate:       ## Apply every SQL file in infra/postgres (all idempotent)
	uv run python -m common.migrate

seed:          ## Load ingestion/seed/companies.csv into core.companies
	uv run python -m ingestion.collector.seed

collect:       ## Run the job collector once (add ARGS="--limit 5" to try a few boards)
	uv run python -m ingestion.collector.run $(ARGS)

enrich:        ## Enrich jobs from Kafka until the topic is drained (ARGS="--max-messages 50" to try)
	uv run python -m enrichment.worker --until-idle $(ARGS)

eval-sample:   ## Write 100 random enriched jobs to evals/extraction/labels.jsonl for hand-labeling
	uv run python -m evals.extraction.sample $(ARGS)

eval-score:    ## Compare hand labels with the model's extraction, field by field
	uv run python -m evals.extraction.score $(ARGS)

match-sample:  ## Write 50 of your matches to evals/matching/labels.jsonl to label good/bad
	uv run python -m evals.matching.sample

match-score:   ## precision@10 of the match ranking, from your labels
	uv run python -m evals.matching.score

dbt:           ## Rebuild the analytics tables and run their data tests (ARGS="--select fct_jobs")
	set -a && . ./.env && set +a && cd analytics && \
		uv run --group analytics dbt build --profiles-dir . $(ARGS)

api:           ## Start the API on http://localhost:8000 (docs at /docs)
	uv run uvicorn api.main:app --reload --port 8000

web:           ## Start the dashboard on http://localhost:3000 (needs `make api` running)
	cd web && npm run dev

images:        ## Build the two Docker images (jobradar-app, jobradar-web)
	docker build -f infra/docker/Dockerfile.python -t jobradar-app:dev .
	docker build -t jobradar-web:dev web

tf-check:      ## Format-check and validate the Terraform (uses Terraform in Docker; nothing is applied)
	docker run --rm -v "$(CURDIR)/infra/terraform:/tf" -w /tf hashicorp/terraform:1.9 fmt -check
	docker run --rm -v "$(CURDIR)/infra/terraform:/tf" -w /tf hashicorp/terraform:1.9 init -backend=false -input=false
	docker run --rm -v "$(CURDIR)/infra/terraform:/tf" -w /tf hashicorp/terraform:1.9 validate

test:          ## All tests (smoke tests need `make up` first)
	uv run pytest -q
	cd extension && npm test --silent

test-unit:     ## Unit tests only, no services needed
	uv run pytest -q tests/unit

validate-seeds: ## Check every company in the seed list against its job-board API
	uv run python ingestion/scripts/validate_companies.py
