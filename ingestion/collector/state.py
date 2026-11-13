"""Postgres reads/writes for the collector: companies, per-job state, run log."""

import json

import psycopg

from .changes import ChangeSet
from .models import Company


def load_companies(
    conn: psycopg.Connection,
    ats: str | None = None,
    slug: str | None = None,
    limit: int | None = None,
) -> list[Company]:
    sql = "SELECT id, name, ats, board_slug FROM core.companies WHERE active"
    params: list = []
    if ats:
        sql += " AND ats = %s"
        params.append(ats)
    if slug:
        sql += " AND board_slug = %s"
        params.append(slug)
    sql += " ORDER BY id"
    if limit:
        sql += " LIMIT %s"
        params.append(limit)
    return [Company(*row) for row in conn.execute(sql, params)]


def load_open_fingerprints(conn: psycopg.Connection, company: Company) -> dict[str, str]:
    rows = conn.execute(
        "SELECT job_key, fingerprint FROM core.job_postings_state "
        "WHERE company_id = %s AND closed_at IS NULL",
        (company.id,),
    )
    return dict(rows.fetchall())


def apply_changes(
    conn: psycopg.Connection, company: Company, cs: ChangeSet, run_id: str, now
) -> None:
    """Record the board's new state in ONE transaction: all of it lands, or none of it."""
    with conn.transaction():
        upserts = [
            (
                j.job_key(company),
                company.id,
                j.external_id,
                j.title,
                j.fingerprint(),
                now,
                now,
                now,
                run_id,
            )
            for j in cs.created + cs.updated
        ]
        if upserts:
            # Re-seeing a closed job (reopened) clears closed_at again.
            conn.cursor().executemany(
                """
                INSERT INTO core.job_postings_state
                    (job_key, company_id, external_id, title, fingerprint,
                     first_seen_at, last_seen_at, last_changed_at, closed_at, last_run_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, %s)
                ON CONFLICT (job_key) DO UPDATE SET
                    title = EXCLUDED.title,
                    fingerprint = EXCLUDED.fingerprint,
                    last_seen_at = EXCLUDED.last_seen_at,
                    last_changed_at = EXCLUDED.last_changed_at,
                    closed_at = NULL,
                    last_run_id = EXCLUDED.last_run_id
                """,
                upserts,
            )
        if cs.unchanged:
            conn.execute(
                "UPDATE core.job_postings_state SET last_seen_at = %s, last_run_id = %s "
                "WHERE job_key = ANY(%s)",
                (now, run_id, [j.job_key(company) for j in cs.unchanged]),
            )
        if cs.closed_keys:
            conn.execute(
                "UPDATE core.job_postings_state SET closed_at = %s, last_run_id = %s "
                "WHERE job_key = ANY(%s)",
                (now, run_id, cs.closed_keys),
            )


def start_run(conn: psycopg.Connection, run_id: str, now) -> None:
    conn.execute(
        "INSERT INTO core.ingestion_runs (run_id, started_at, status) VALUES (%s, %s, 'running')",
        (run_id, now),
    )
    conn.commit()


def finish_run(conn: psycopg.Connection, run_id: str, now, stats: dict, errors: list) -> str:
    if stats["boards_ok"] == 0:
        status = "failed"
    elif stats["boards_failed"]:
        status = "partial"
    else:
        status = "succeeded"
    conn.execute(
        """
        UPDATE core.ingestion_runs SET finished_at = %s, status = %s,
            boards_ok = %s, boards_failed = %s, jobs_seen = %s,
            jobs_created = %s, jobs_updated = %s, jobs_closed = %s, errors = %s
        WHERE run_id = %s
        """,
        (
            now,
            status,
            stats["boards_ok"],
            stats["boards_failed"],
            stats["jobs_seen"],
            stats["jobs_created"],
            stats["jobs_updated"],
            stats["jobs_closed"],
            json.dumps(errors),
            run_id,
        ),
    )
    conn.commit()
    return status
