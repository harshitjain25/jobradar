"""Gauges the monitoring dashboard reads: how fresh the data is and what is in the tables.

OpenTelemetry calls `observe` every export interval. The numbers come from one small query,
cached for 30 seconds so monitoring never adds real load to Postgres.
"""

import time

from opentelemetry.metrics import Observation

from common import telemetry

QUERY = """
SELECT
  (SELECT extract(epoch FROM now() - max(finished_at)) FROM core.ingestion_runs
    WHERE status IN ('succeeded', 'partial'))                         AS collect_age,
  (SELECT extract(epoch FROM now() - max(enriched_at)) FROM core.jobs) AS enrich_age,
  (SELECT count(*) FROM core.jobs WHERE status = 'open')              AS open_jobs,
  (SELECT count(*) FROM core.job_postings_state s
    WHERE s.closed_at IS NULL
      AND NOT EXISTS (SELECT 1 FROM core.jobs j WHERE j.job_key = s.job_key
                      AND j.fingerprint = s.fingerprint))              AS not_enriched,
  (SELECT count(*) FROM core.application_events WHERE published_at IS NULL) AS outbox,
  (SELECT coalesce(sum(cost_usd), 0) FROM core.llm_calls
    WHERE created_at > now() - interval '24 hours')                      AS spend_24h
"""
NAMES = {
    "collect_age": ("jobradar_seconds_since_collect", "Seconds since the last good collector run"),
    "enrich_age": ("jobradar_seconds_since_enrich", "Seconds since a job was last enriched"),
    "open_jobs": ("jobradar_open_jobs", "Open jobs in core.jobs"),
    "not_enriched": ("jobradar_jobs_waiting_for_enrichment", "Open postings not enriched yet"),
    "outbox": ("jobradar_outbox_unpublished", "Application events not yet sent to Kafka"),
    # From the call log, not a counter: short runs end before a counter rate can be computed.
    "spend_24h": ("jobradar_llm_spend_usd_24h", "LLM spend in the last 24 hours"),
}


def register(pool) -> None:
    if not telemetry.enabled():
        return
    cache: dict = {"at": 0.0, "row": {}}

    def read() -> dict:
        if time.monotonic() - cache["at"] > 30:
            try:
                with pool.connection() as conn:
                    cur = conn.execute(QUERY)
                    cache["row"] = dict(
                        zip([d.name for d in cur.description], cur.fetchone(), strict=True)
                    )
            except Exception:  # noqa: BLE001  monitoring must never break the API
                cache["row"] = {}
            cache["at"] = time.monotonic()
        return cache["row"]

    def observer(key: str):
        def observe(_options):
            value = read().get(key)
            return [] if value is None else [Observation(float(value))]

        return observe

    for key, (name, description) in NAMES.items():
        telemetry.meter.create_observable_gauge(
            name, callbacks=[observer(key)], description=description
        )
