-- Runs once, the first time the Postgres volume is created.
-- Real tables arrive through migrations in Phase 2; this only prepares the ground.

CREATE EXTENSION IF NOT EXISTS vector;     -- pgvector: embeddings + similarity search
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- fuzzy text matching (company/title dedupe)

CREATE SCHEMA IF NOT EXISTS core;          -- cleaned, app-facing tables (jobs, companies, applications)
CREATE SCHEMA IF NOT EXISTS analytics;     -- dbt-built marts (Phase 3)

-- Companies we track. Loaded from ingestion/seed/companies.csv.
CREATE TABLE IF NOT EXISTS core.companies (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    ats         TEXT NOT NULL CHECK (ats IN ('greenhouse', 'lever', 'ashby')),
    board_slug  TEXT NOT NULL,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ats, board_slug)
);
