-- Phase 1: tables the collector needs.
-- Every statement is idempotent (IF NOT EXISTS), so `make migrate` is safe to run any time.

-- One row per job posting we have ever seen. This is how we detect what changed:
-- we compare today's fingerprint with the one stored here.
CREATE TABLE IF NOT EXISTS core.job_postings_state (
    job_key          TEXT PRIMARY KEY,               -- "<ats>:<board_slug>:<external_id>"
    company_id       BIGINT NOT NULL REFERENCES core.companies(id),
    external_id      TEXT NOT NULL,                  -- the job's id on Greenhouse/Lever/Ashby
    title            TEXT NOT NULL,
    fingerprint      TEXT NOT NULL,                  -- sha256 of the fields we care about
    first_seen_at    TIMESTAMPTZ NOT NULL,
    last_seen_at     TIMESTAMPTZ NOT NULL,           -- last run that still saw it open
    last_changed_at  TIMESTAMPTZ NOT NULL,           -- last run where the fingerprint changed
    closed_at        TIMESTAMPTZ,                    -- NULL = still open
    last_run_id      TEXT NOT NULL
);

-- "Give me this company's open jobs" is the query every run makes, so index exactly that.
CREATE INDEX IF NOT EXISTS job_postings_state_open_by_company
    ON core.job_postings_state (company_id) WHERE closed_at IS NULL;

-- One row per collector run: an audit log and the data behind a "pipeline health" chart later.
CREATE TABLE IF NOT EXISTS core.ingestion_runs (
    run_id         TEXT PRIMARY KEY,
    started_at     TIMESTAMPTZ NOT NULL,
    finished_at    TIMESTAMPTZ,
    status         TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'partial', 'failed')),
    boards_ok      INT NOT NULL DEFAULT 0,
    boards_failed  INT NOT NULL DEFAULT 0,
    jobs_seen      INT NOT NULL DEFAULT 0,
    jobs_created   INT NOT NULL DEFAULT 0,
    jobs_updated   INT NOT NULL DEFAULT 0,
    jobs_closed    INT NOT NULL DEFAULT 0,
    errors         JSONB NOT NULL DEFAULT '[]'::jsonb   -- [{"board": "...", "error": "..."}]
);
