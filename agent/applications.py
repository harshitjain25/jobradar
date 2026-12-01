"""Saved jobs and their journey: saved -> applied -> interview -> offer / rejected.

Status changes use the transactional outbox pattern: the new status and an event row are
written in ONE database transaction, and a separate step publishes unpublished event rows to
Kafka (`applications.events`) and marks them. If Kafka is down, the status change still
succeeds and the event is sent later, so the database and the stream cannot disagree.
"""

import json
import re
from urllib.parse import parse_qs, urlparse

STATUSES = ("saved", "applied", "interview", "offer", "rejected", "withdrawn")
TOPIC = "applications.events"
FOLLOW_UP_DAYS = 10

COLUMNS = """id, job_key, status, title, company_name, url, role_family, seniority, match_score,
    package, package_model, package_at, notes, saved_at, applied_at, status_changed_at"""


def _rows(cur) -> list[dict]:
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def get(conn, application_id: int) -> dict | None:
    found = _rows(
        conn.execute(f"SELECT {COLUMNS} FROM core.applications WHERE id = %s", (application_id,))
    )
    return found[0] if found else None


def get_by_job(conn, job_key: str) -> dict | None:
    found = _rows(
        conn.execute(f"SELECT {COLUMNS} FROM core.applications WHERE job_key = %s", (job_key,))
    )
    return found[0] if found else None


def list_all(conn) -> list[dict]:
    """Everything except the (large) package text; has_package says whether one exists."""
    return _rows(
        conn.execute(
            """SELECT id, job_key, status, title, company_name, url, role_family, seniority,
                  match_score, package IS NOT NULL AS has_package,
                  (package -> 'grounding' ->> 'flagged')::int AS flagged_claims,
                  notes, saved_at, applied_at, status_changed_at,
                  status = 'applied'
                    AND status_changed_at < now() - make_interval(days => %s) AS needs_follow_up
           FROM core.applications ORDER BY status_changed_at DESC""",
            (FOLLOW_UP_DAYS,),
        )
    )


def save_job(conn, job: dict, resume_id: int | None, score: int | None) -> dict:
    """Idempotent: saving the same job twice returns the existing application."""
    with conn.transaction():
        row = conn.execute(
            """INSERT INTO core.applications
                   (job_key, resume_id, title, company_name, url, role_family, seniority,
                    match_score)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (job_key) DO NOTHING RETURNING id""",
            (
                job["job_key"],
                resume_id,
                job["title"],
                job["company_name"],
                job["url"],
                job["role_family"],
                job["seniority"],
                score,
            ),
        ).fetchone()
        if row:
            conn.execute(
                "INSERT INTO core.application_events (application_id, to_status) "
                "VALUES (%s, 'saved')",
                (row[0],),
            )
    return get_by_job(conn, job["job_key"])


def set_status(conn, application_id: int, status: str, source: str = "dashboard") -> dict | None:
    """Change the status and record the event in the same transaction (the outbox write)."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    with conn.transaction():
        row = conn.execute(
            "SELECT status FROM core.applications WHERE id = %s FOR UPDATE", (application_id,)
        ).fetchone()
        if not row:
            return None
        if row[0] != status:
            conn.execute(
                """UPDATE core.applications
                   SET status = %s, status_changed_at = now(),
                       applied_at = CASE WHEN %s = 'applied' THEN coalesce(applied_at, now())
                                         ELSE applied_at END
                   WHERE id = %s""",
                (status, status, application_id),
            )
            conn.execute(
                """INSERT INTO core.application_events
                       (application_id, from_status, to_status, source)
                   VALUES (%s, %s, %s, %s)""",
                (application_id, row[0], status, source),
            )
    return get(conn, application_id)


def set_notes(conn, application_id: int, notes: str) -> None:
    conn.execute("UPDATE core.applications SET notes = %s WHERE id = %s", (notes, application_id))


def save_package(conn, application_id: int, package: dict, model: str) -> None:
    conn.execute(
        """UPDATE core.applications
           SET package = %s, package_model = %s, package_at = now() WHERE id = %s""",
        (json.dumps(package), model, application_id),
    )


def delete(conn, application_id: int) -> bool:
    return (
        conn.execute("DELETE FROM core.applications WHERE id = %s", (application_id,)).rowcount > 0
    )


def publish_pending(conn, producer, limit: int = 200) -> int:
    """The outbox relay: send unpublished events to Kafka, then mark them as sent.
    Rows are locked with SKIP LOCKED so two relays never send the same event twice at once;
    a crash between "sent" and "marked" re-sends it, so consumers must dedupe on event id."""
    failures: list[str] = []
    with conn.transaction():
        events = _rows(
            conn.execute(
                """SELECT e.id, e.application_id, e.from_status, e.to_status, e.source,
                      e.created_at, a.job_key, a.company_name, a.title, a.role_family, a.seniority
               FROM core.application_events e JOIN core.applications a ON a.id = e.application_id
               WHERE e.published_at IS NULL
               ORDER BY e.id LIMIT %s FOR UPDATE OF e SKIP LOCKED""",
                (limit,),
            )
        )
        if not events:
            return 0
        ids = [ev["id"] for ev in events]
        for ev in events:
            payload = {**ev, "event_id": ev["id"], "created_at": ev["created_at"].isoformat()}
            del payload["id"]
            producer.produce(
                TOPIC,
                key=str(
                    ev["application_id"]
                ).encode(),  # one application -> one partition -> in order
                value=json.dumps(payload).encode(),
                on_delivery=lambda err, _msg: failures.append(str(err)) if err else None,
            )
        remaining = producer.flush(10)
        if remaining or failures:
            raise RuntimeError(f"Kafka did not confirm {remaining or len(failures)} event(s)")
        conn.execute(
            "UPDATE core.application_events SET published_at = now() WHERE id = ANY(%s)",
            (ids,),
        )
    return len(events)


def insights(conn) -> dict:
    """Response rates: of the applications sent, how many reached an interview or offer."""

    def by(column: str) -> list[dict]:
        return _rows(
            conn.execute(
                f"""SELECT coalesce({column}, 'unknown') AS name,
                       count(*) FILTER (WHERE applied_at IS NOT NULL) AS applied,
                       count(*) FILTER (WHERE status IN ('interview', 'offer')) AS responded,
                       count(*) FILTER (WHERE status = 'rejected') AS rejected
                FROM core.applications
                GROUP BY 1 HAVING count(*) FILTER (WHERE applied_at IS NOT NULL) > 0
                ORDER BY applied DESC, name"""
            )
        )

    [totals] = _rows(
        conn.execute(
            """SELECT count(*) AS saved_or_later,
                  count(*) FILTER (WHERE applied_at IS NOT NULL) AS applied,
                  count(*) FILTER (WHERE status IN ('interview', 'offer')) AS responded,
                  count(*) FILTER (WHERE status = 'offer') AS offers,
                  count(*) FILTER (WHERE status = 'rejected') AS rejected,
                  count(*) FILTER (WHERE status = 'applied'
                      AND status_changed_at < now() - make_interval(days => %s)) AS need_follow_up,
                  round(avg(match_score) FILTER (WHERE status IN ('interview', 'offer')))
                      AS avg_score_responded,
                  round(avg(match_score) FILTER (WHERE status = 'rejected')) AS avg_score_rejected
           FROM core.applications""",
            (FOLLOW_UP_DAYS,),
        )
    )
    return {
        "totals": totals,
        "by_role_family": by("role_family"),
        "by_seniority": by("seniority"),
        "by_company": by("company_name"),
    }


# ---------------------------------------------------------------- URL -> job_key

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def job_key_from_url(url: str) -> tuple[str | None, str | None]:
    """Work out which job an application page belongs to.
    Returns (exact job_key, or None) and (a LIKE pattern to try when the board is unknown)."""
    u = urlparse(url)
    host, path = u.netloc.lower(), u.path
    if host.endswith("greenhouse.io"):
        m = re.match(r"^/(?:embed/job_app|[^/]+/jobs/(\d+))", path)
        slug = path.strip("/").split("/")[0]
        if m and m.group(1):
            return f"greenhouse:{slug}:{m.group(1)}", None
        token = parse_qs(u.query).get("token", [None])[0]
        if token and token.isdigit():
            return None, f"greenhouse:%:{token}"
    if host == "jobs.lever.co":
        m = re.match(rf"^/([^/]+)/({UUID})", path)
        if m:
            return f"lever:{m.group(1)}:{m.group(2)}", None
    if host == "jobs.ashbyhq.com":
        m = re.match(rf"^/([^/]+)/({UUID})", path)
        if m:
            return f"ashby:{m.group(1)}:{m.group(2)}", None
    # A company's own careers page that embeds Greenhouse: ...?gh_jid=12345
    gh_jid = parse_qs(u.query).get("gh_jid", [None])[0]
    if gh_jid and gh_jid.isdigit():
        return None, f"greenhouse:%:{gh_jid}"
    return None, None
