COMPOSE = docker compose --env-file .env -f infra/docker-compose.yml

.PHONY: up down nuke ps logs psql test validate-seeds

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

test:          ## Smoke-test that every service is reachable
	uv run pytest -q

validate-seeds: ## Check every company in the seed list against its job-board API
	uv run python ingestion/scripts/validate_companies.py
