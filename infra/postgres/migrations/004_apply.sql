-- Phases 4-6: resume, preferences, applications. Idempotent like the other migrations.

-- A resume the user uploaded. The original PDF is kept so the browser extension can attach
-- it to an application form. `lines` is the text split into numbered lines: generated
-- application text must point back at these lines (the grounding check).
CREATE TABLE IF NOT EXISTS core.resumes (
    id            BIGSERIAL PRIMARY KEY,
    filename      TEXT NOT NULL,
    pdf           BYTEA NOT NULL,
    text          TEXT NOT NULL,
    lines         TEXT[] NOT NULL,
    parsed        JSONB NOT NULL,              -- ResumeProfile (agent/resume.py)
    skills        TEXT[] NOT NULL DEFAULT '{}',
    years_experience REAL NOT NULL DEFAULT 0,
    embedding     vector(384) NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- At most one active resume at a time.
CREATE UNIQUE INDEX IF NOT EXISTS resumes_one_active ON core.resumes (is_active) WHERE is_active;

-- One row: the user's job preferences and standard application answers (agent/profile.py).
CREATE TABLE IF NOT EXISTS core.profile (
    id          INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    data        JSONB NOT NULL DEFAULT '{}',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per job the user saved. The same row moves through the tracker's columns.
CREATE TABLE IF NOT EXISTS core.applications (
    id            BIGSERIAL PRIMARY KEY,
    job_key       TEXT NOT NULL UNIQUE,
    resume_id     BIGINT REFERENCES core.resumes(id),
    status        TEXT NOT NULL DEFAULT 'saved'
                  CHECK (status IN ('saved', 'applied', 'interview', 'offer', 'rejected', 'withdrawn')),
    -- A snapshot of the job, so the tracker still works after the posting closes.
    title         TEXT NOT NULL,
    company_name  TEXT NOT NULL,
    url           TEXT,
    role_family   TEXT,
    seniority     TEXT,
    match_score   REAL,
    package       JSONB,                       -- tailored bullets, cover letter, answers
    package_model TEXT,
    package_at    TIMESTAMPTZ,
    notes         TEXT NOT NULL DEFAULT '',
    saved_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    applied_at    TIMESTAMPTZ,
    status_changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS applications_status_idx ON core.applications (status);

-- Every status change, in order. This is the history behind the insights, and each row is
-- also published to the Kafka topic applications.events.
CREATE TABLE IF NOT EXISTS core.application_events (
    id              BIGSERIAL PRIMARY KEY,
    application_id  BIGINT NOT NULL REFERENCES core.applications(id) ON DELETE CASCADE,
    from_status     TEXT,
    to_status       TEXT NOT NULL,
    source          TEXT NOT NULL DEFAULT 'dashboard',   -- dashboard | extension
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at    TIMESTAMPTZ                          -- NULL until Kafka confirmed it
);
CREATE INDEX IF NOT EXISTS application_events_app_idx ON core.application_events (application_id);
