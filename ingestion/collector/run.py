"""Run the collector once:  python -m ingestion.collector.run [--limit N] [--ats X] [--company SLUG]

For every active company:
  1. fetch the board (async, a few at a time, with retries)
  2. normalize the jobs into one shape
  3. save the raw response to S3                 (data lake: replay/history)
  4. diff against last run's fingerprints         (created / updated / unchanged / closed)
  5. publish created/updated/closed events to Kafka topic jobs.raw, and wait for confirmation
  6. only then record the new state in Postgres   (so a crash means "resend", never "lose")
One board failing never stops the others; the run is logged in core.ingestion_runs.
"""

import argparse
import asyncio
import logging
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import psycopg

from common import telemetry

from . import state
from .boards import BoardFetchError, BoardNotFound, fetch_board, normalize
from .changes import compute_changes
from .config import Settings, load_settings
from .models import Company
from .publisher import JobEventPublisher, PublishError
from .storage import RawStore

log = logging.getLogger("collector")
SCHEMA_VERSION = 1


@dataclass
class BoardResult:
    company: Company
    ok: bool
    seen: int = 0
    created: int = 0
    updated: int = 0
    closed: int = 0
    republished: int = 0
    error: str | None = None


class Collector:
    def __init__(self, settings: Settings, run_id: str, now: datetime, republish: bool = False):
        self.settings = settings
        self.republish = republish
        self.run_id = run_id
        self.now = now
        self.store = RawStore(settings)
        self.publisher = JobEventPublisher(settings.kafka_bootstrap, settings.topic_raw)

    def _event(self, event_type: str, company: Company, key: str, job, uri: str) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "event_type": event_type,  # created | updated | closed
            "job_key": key,
            "fingerprint": job.fingerprint() if job else None,
            "run_id": self.run_id,
            "observed_at": self.now.isoformat(),
            "raw_snapshot_uri": uri,
            "company": {
                "id": company.id,
                "name": company.name,
                "ats": company.ats,
                "board_slug": company.board_slug,
            },
            "job": job.to_dict() if job else None,
        }

    def process_board(self, company: Company, payload) -> BoardResult:
        """Runs in a worker thread (S3, Kafka and Postgres clients here are blocking)."""
        jobs = normalize(company, payload)
        uri = self.store.put_board_snapshot(
            company, self.run_id, self.now.date().isoformat(), payload
        )
        with psycopg.connect(self.settings.postgres_dsn) as conn:
            cs = compute_changes(company, jobs, state.load_open_fingerprints(conn, company))
            if cs.skipped_mass_close:
                log.warning(
                    "%s returned 0 jobs; skipped closing its open jobs (guard)", company.label
                )

            batch = self.publisher.batch()
            for job in cs.created:
                batch.publish(
                    job.job_key(company),
                    self._event("created", company, job.job_key(company), job, uri),
                )
            for job in cs.updated:
                batch.publish(
                    job.job_key(company),
                    self._event("updated", company, job.job_key(company), job, uri),
                )
            for key in cs.closed_keys:
                batch.publish(key, self._event("closed", company, key, None, uri))
            # --republish: also send every unchanged open job again. Consumers dedupe on
            # job_key + fingerprint, so this is safe; it refills Kafka after messages expired.
            republished = cs.unchanged if self.republish else []
            for job in republished:
                batch.publish(
                    job.job_key(company),
                    self._event("updated", company, job.job_key(company), job, uri),
                )
            batch.wait()  # raises PublishError -> state NOT updated -> resent next run

            state.apply_changes(conn, company, cs, self.run_id, self.now)

        return BoardResult(
            company,
            ok=True,
            seen=len(jobs),
            created=len(cs.created),
            updated=len(cs.updated),
            closed=len(cs.closed_keys),
            republished=len(republished),
        )

    async def collect_one(
        self, client: httpx.AsyncClient, sem: asyncio.Semaphore, company: Company
    ) -> BoardResult:
        try:
            async with sem:
                payload = await fetch_board(client, company)
            result = await asyncio.to_thread(self.process_board, company, payload)
        except BoardNotFound:
            result = BoardResult(company, ok=False, error="board not found (404)")
        except (BoardFetchError, PublishError) as exc:
            result = BoardResult(company, ok=False, error=str(exc))
        except Exception as exc:  # one bad board must not kill the run
            log.exception("%s: unexpected error", company.label)
            result = BoardResult(company, ok=False, error=f"{type(exc).__name__}: {exc}")

        if result.ok:
            log.info(
                "%-32s %5d jobs  +%-4d ~%-4d -%d",
                company.label,
                result.seen,
                result.created,
                result.updated,
                result.closed,
            )
        else:
            log.error("%-32s FAILED: %s", company.label, result.error)
        return result

    async def run(self, companies: list[Company], concurrency: int) -> list[BoardResult]:
        sem = asyncio.Semaphore(concurrency)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90, connect=15),
            headers={"User-Agent": self.settings.user_agent},
            follow_redirects=True,
        ) as client:
            results = await asyncio.gather(*(self.collect_one(client, sem, c) for c in companies))
        self.publisher.close()
        return list(results)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect job postings from public boards.")
    parser.add_argument("--limit", type=int, help="only the first N companies")
    parser.add_argument("--ats", choices=["greenhouse", "lever", "ashby"])
    parser.add_argument("--company", help="a single board slug")
    parser.add_argument("--concurrency", type=int, default=8, help="boards fetched at once")
    parser.add_argument(
        "--republish",
        action="store_true",
        help="also publish unchanged open jobs (refill Kafka after its messages expired)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S"
    )
    for noisy in ("httpx", "botocore", "boto3", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    telemetry.setup("collector")
    settings = load_settings()
    now = datetime.now(UTC).replace(microsecond=0)
    run_id = "run-" + now.strftime("%Y%m%dT%H%M%SZ")

    with psycopg.connect(settings.postgres_dsn) as conn:
        companies = state.load_companies(conn, args.ats, args.company, args.limit)
        if not companies:
            log.error("No companies selected. Did you run `make seed`?")
            return 1
        state.start_run(conn, run_id, now)

    log.info("%s: collecting %d boards (concurrency %d)", run_id, len(companies), args.concurrency)
    t0 = time.monotonic()
    collector = Collector(settings, run_id, now, args.republish)
    results = asyncio.run(collector.run(companies, args.concurrency))

    ok = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    stats = {
        "boards_ok": len(ok),
        "boards_failed": len(failed),
        "jobs_seen": sum(r.seen for r in ok),
        "jobs_created": sum(r.created for r in ok),
        "jobs_updated": sum(r.updated for r in ok),
        "jobs_closed": sum(r.closed for r in ok),
    }
    errors = [{"board": r.company.label, "error": r.error} for r in failed]
    telemetry.boards.add(len(ok), {"result": "ok"})
    telemetry.boards.add(len(failed), {"result": "failed"})
    for change in ("created", "updated", "closed"):
        telemetry.jobs_collected.add(stats[f"jobs_{change}"], {"change": change})
    with psycopg.connect(settings.postgres_dsn) as conn:
        status = state.finish_run(conn, run_id, datetime.now(UTC), stats, errors)

    log.info(
        "%s %s in %.0fs | boards ok %d, failed %d | jobs seen %d: +%d created, ~%d updated, "
        "-%d closed, %d republished",
        run_id,
        status.upper(),
        time.monotonic() - t0,
        stats["boards_ok"],
        stats["boards_failed"],
        stats["jobs_seen"],
        stats["jobs_created"],
        stats["jobs_updated"],
        stats["jobs_closed"],
        sum(r.republished for r in ok),
    )
    telemetry.shutdown()  # a short-lived process must flush before it exits
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
