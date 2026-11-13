COMPOSE = docker compose --env-file .env -f infra/docker-compose.yml

.PHONY: up down nuke ps logs psql migrate seed collect test test-unit validate-seeds

up:            ## Start the local stack
	$(COMPOSE) up -d
	$(COMPOSE) ps

down:          ## Stop containers, keep data
	$(COMPOSE) down

nuke:          ## Stop containers AND delete all data volumes
	$(COMPOSE) down -v

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f --tail=100

psql:          ## Open a SQL shell in Postgres
	$(COMPOSE) exec postgres sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

migrate:       ## Apply every SQL file in infra/postgres (all idempotent)
	@for f in infra/postgres/init.sql infra/postgres/migrations/*.sql; do \
		echo "applying $$f"; \
		$(COMPOSE) exec -T postgres sh -c 'psql -q -v ON_ERROR_STOP=1 -U $$POSTGRES_USER -d $$POSTGRES_DB' < $$f || exit 1; \
	done

seed:          ## Load ingestion/seed/companies.csv into core.companies
	uv run python -m ingestion.collector.seed

collect:       ## Run the job collector once (add ARGS="--limit 5" to try a few boards)
	uv run python -m ingestion.collector.run $(ARGS)

test:          ## All tests (smoke tests need `make up` first)
	uv run pytest -q

test-unit:     ## Unit tests only, no services needed
	uv run pytest -q tests/unit

validate-seeds: ## Check every company in the seed list against its job-board API
	uv run python ingestion/scripts/validate_companies.py
