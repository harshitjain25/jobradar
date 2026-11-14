-- Phase 2: enriched jobs (one row per posting, with AI-extracted fields + embedding)
-- and an LLM call log (cost, latency, failures). Idempotent: safe to run again.

CREATE TABLE IF NOT EXISTS core.jobs (
    job_key            TEXT PRIMARY KEY,                 -- ats:board:external_id
    company_id         BIGINT NOT NULL REFERENCES core.companies(id),
    fingerprint        TEXT NOT NULL,                    -- version of the posting this row reflects
    status             TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),

    -- from the job board (already structured)
    title              TEXT NOT NULL,
    url                TEXT,
    apply_url          TEXT,
    locations          TEXT[] NOT NULL DEFAULT '{}',
    department         TEXT,
    employment_type    TEXT,
    workplace_type     TEXT,
    is_remote          BOOLEAN,
    compensation_text  TEXT,
    posted_at          TIMESTAMPTZ,
    description_text   TEXT NOT NULL,                    -- HTML stripped

    -- extracted by the LLM (see enrichment/schema.py)
    role_family        TEXT,
    seniority          TEXT,
    years_min          SMALLINT,
    years_max          SMALLINT,
    required_skills    TEXT[] NOT NULL DEFAULT '{}',
    preferred_skills   TEXT[] NOT NULL DEFAULT '{}',
    degree_min         TEXT,
    visa_sponsorship   TEXT,
    remote_policy      TEXT,
    countries          TEXT[] NOT NULL DEFAULT '{}',
    salary_min         NUMERIC,
    salary_max         NUMERIC,
    salary_currency    TEXT,
    salary_period      TEXT,
    new_grad_friendly  BOOLEAN,
    summary            TEXT,
    extraction         JSONB,                            -- full validated output, for replay/debug
    extractor_version  TEXT,
    model              TEXT,

    embedding          vector(384),                      -- bge-small-en-v1.5
    first_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    enriched_at        TIMESTAMPTZ,
    closed_at          TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS jobs_open_role_idx ON core.jobs (role_family, seniority) WHERE status = 'open';
CREATE INDEX IF NOT EXISTS jobs_company_idx ON core.jobs (company_id);
CREATE INDEX IF NOT EXISTS jobs_required_skills_idx ON core.jobs USING gin (required_skills);
CREATE INDEX IF NOT EXISTS jobs_title_trgm_idx ON core.jobs USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS jobs_embedding_idx ON core.jobs USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS core.llm_calls (
    id                 BIGSERIAL PRIMARY KEY,
    job_key            TEXT NOT NULL,
    fingerprint        TEXT NOT NULL,
    purpose            TEXT NOT NULL DEFAULT 'extract',
    model              TEXT NOT NULL,
    extractor_version  TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('ok', 'refusal', 'truncated', 'invalid', 'error')),
    input_tokens       INTEGER,
    output_tokens      INTEGER,
    cost_usd           NUMERIC(12, 6),
    latency_ms         INTEGER,
    error              TEXT,
    request_id         TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS llm_calls_created_idx ON core.llm_calls (created_at);
