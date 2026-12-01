"""Postgres reads/writes for the enrichment worker (core.jobs and core.llm_calls)."""

from datetime import datetime

from psycopg import Connection
from psycopg.types.json import Jsonb

from common import telemetry

from .extractor import CallStats
from .schema import JobExtraction


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def already_enriched(conn: Connection, job_key: str, fingerprint: str, version: str) -> bool:
    """True if this exact version of the posting was already enriched by this extractor.

    This is the consumer-side dedupe that makes at-least-once delivery safe: a resent
    Kafka message costs one indexed lookup, not another LLM call.
    """
    row = conn.execute(
        """SELECT 1 FROM core.jobs
           WHERE job_key = %s AND fingerprint = %s AND extractor_version = %s
             AND enriched_at IS NOT NULL""",
        (job_key, fingerprint, version),
    ).fetchone()
    return row is not None


def reopen(conn: Connection, job_key: str) -> None:
    conn.execute(
        """UPDATE core.jobs SET status = 'open', closed_at = NULL
           WHERE job_key = %s AND status <> 'open'""",
        (job_key,),
    )


def upsert_job(
    conn: Connection,
    event: dict,
    description_text: str,
    ex: JobExtraction,
    embedding,
    stats: CallStats,
    version: str,
) -> None:
    job, company = event["job"], event["company"]
    salary = ex.salary
    conn.execute(
        """
        INSERT INTO core.jobs (
            job_key, company_id, fingerprint, status, title, url, apply_url, locations,
            department, employment_type, workplace_type, is_remote, compensation_text, posted_at,
            description_text, role_family, seniority, years_min, years_max, required_skills,
            preferred_skills, degree_min, visa_sponsorship, remote_policy, countries, salary_min,
            salary_max, salary_currency, salary_period, new_grad_friendly, summary, extraction,
            extractor_version, model, embedding, first_seen_at, enriched_at, closed_at
        ) VALUES (
            %(job_key)s, %(company_id)s, %(fingerprint)s, 'open', %(title)s, %(url)s,
            %(apply_url)s, %(locations)s, %(department)s, %(employment_type)s,
            %(workplace_type)s, %(is_remote)s, %(compensation_text)s, %(posted_at)s,
            %(description_text)s, %(role_family)s, %(seniority)s, %(years_min)s, %(years_max)s,
            %(required_skills)s, %(preferred_skills)s, %(degree_min)s, %(visa_sponsorship)s,
            %(remote_policy)s, %(countries)s, %(salary_min)s, %(salary_max)s,
            %(salary_currency)s, %(salary_period)s, %(new_grad_friendly)s, %(summary)s,
            %(extraction)s, %(extractor_version)s, %(model)s, %(embedding)s, %(observed_at)s,
            now(), NULL
        )
        ON CONFLICT (job_key) DO UPDATE SET
            fingerprint = EXCLUDED.fingerprint, status = 'open', title = EXCLUDED.title,
            url = EXCLUDED.url, apply_url = EXCLUDED.apply_url, locations = EXCLUDED.locations,
            department = EXCLUDED.department, employment_type = EXCLUDED.employment_type,
            workplace_type = EXCLUDED.workplace_type, is_remote = EXCLUDED.is_remote,
            compensation_text = EXCLUDED.compensation_text, posted_at = EXCLUDED.posted_at,
            description_text = EXCLUDED.description_text, role_family = EXCLUDED.role_family,
            seniority = EXCLUDED.seniority, years_min = EXCLUDED.years_min,
            years_max = EXCLUDED.years_max, required_skills = EXCLUDED.required_skills,
            preferred_skills = EXCLUDED.preferred_skills, degree_min = EXCLUDED.degree_min,
            visa_sponsorship = EXCLUDED.visa_sponsorship, remote_policy = EXCLUDED.remote_policy,
            countries = EXCLUDED.countries, salary_min = EXCLUDED.salary_min,
            salary_max = EXCLUDED.salary_max, salary_currency = EXCLUDED.salary_currency,
            salary_period = EXCLUDED.salary_period,
            new_grad_friendly = EXCLUDED.new_grad_friendly, summary = EXCLUDED.summary,
            extraction = EXCLUDED.extraction, extractor_version = EXCLUDED.extractor_version,
            model = EXCLUDED.model, embedding = EXCLUDED.embedding, enriched_at = now(),
            closed_at = NULL
        """,
        {
            "job_key": event["job_key"],
            "company_id": company["id"],
            "fingerprint": event["fingerprint"],
            "title": job["title"],
            "url": job.get("url"),
            "apply_url": job.get("apply_url"),
            "locations": job.get("locations") or [],
            "department": job.get("department"),
            "employment_type": job.get("employment_type"),
            "workplace_type": job.get("workplace_type"),
            "is_remote": job.get("is_remote"),
            "compensation_text": job.get("compensation_text"),
            "posted_at": _ts(job.get("posted_at")),
            "description_text": description_text,
            "role_family": ex.role_family,
            "seniority": ex.seniority,
            "years_min": ex.years_min,
            "years_max": ex.years_max,
            "required_skills": ex.required_skills,
            "preferred_skills": ex.preferred_skills,
            "degree_min": ex.degree_min,
            "visa_sponsorship": ex.visa_sponsorship,
            "remote_policy": ex.remote_policy,
            "countries": ex.countries,
            "salary_min": salary.min if salary else None,
            "salary_max": salary.max if salary else None,
            "salary_currency": salary.currency if salary else None,
            "salary_period": salary.period if salary else None,
            "new_grad_friendly": ex.new_grad_friendly,
            "summary": ex.summary,
            "extraction": Jsonb(ex.model_dump()),
            "extractor_version": version,
            "model": stats.model,
            "embedding": embedding,
            "observed_at": _ts(event.get("observed_at")) or datetime.now(),
        },
    )


def mark_closed(conn: Connection, job_key: str, observed_at: str | None) -> bool:
    cur = conn.execute(
        """UPDATE core.jobs SET status = 'closed', closed_at = COALESCE(%s, now())
           WHERE job_key = %s AND status = 'open'""",
        (_ts(observed_at), job_key),
    )
    return cur.rowcount > 0


def log_call(
    conn: Connection,
    job_key: str,
    fingerprint: str,
    version: str,
    status: str,
    stats: CallStats,
    error: str | None = None,
    purpose: str = "extract",
) -> None:
    telemetry.record_llm(purpose, status, stats)
    conn.execute(
        """INSERT INTO core.llm_calls (job_key, fingerprint, purpose, model, extractor_version,
               status, input_tokens, output_tokens, cost_usd, latency_ms, error, request_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            job_key,
            fingerprint,
            purpose,
            stats.model,
            version,
            status,
            stats.input_tokens,
            stats.output_tokens,
            stats.cost_usd,
            stats.latency_ms,
            error,
            stats.request_id,
        ),
    )
