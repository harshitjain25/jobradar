"""Enrichment worker: python -m enrichment.worker [--max-messages N] [--until-idle] [--max-cost USD]

Reads job events from Kafka `jobs.raw` and, for each created/updated posting:
  1. strips the HTML to plain text
  2. skips it if this exact version was already enriched (consumer-side dedupe)
  3. asks Claude for structured fields (validated by Pydantic)
  4. embeds it (384-d vector) and upserts the row into core.jobs
  5. publishes a small `enriched` event to `jobs.enriched`
Closed events mark the row closed. Bad messages go to `jobs.dlq` with the reason.

Offsets are committed only after a whole batch is written to Postgres and every produced
message is confirmed, so a crash means "process again" (deduped), never "lose".
Infrastructure failures (Postgres or Kafka down) stop the worker instead of filling the DLQ.
"""

import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from confluent_kafka import Consumer, KafkaError, Producer

from common import telemetry
from ingestion.collector.config import load_settings

from . import store
from .embedder import Embedder, embedding_text
from .extractor import EXTRACTOR_VERSION, ExtractionError, Extractor
from .html_text import html_to_text

log = logging.getLogger("enrichment")

TOPIC_IN, TOPIC_OUT, TOPIC_DLQ = "jobs.raw", "jobs.enriched", "jobs.dlq"
GROUP_ID = "enrichment"


class DeliveryError(Exception):
    pass


def group_by_key(messages: list) -> OrderedDict:
    """Same job_key -> same list, original order kept. Different keys can run in parallel;
    events for one job must run in order (created before closed)."""
    groups: OrderedDict = OrderedDict()
    for msg in messages:
        key = msg.key().decode() if msg.key() else f"__nokey_{msg.partition()}_{msg.offset()}"
        groups.setdefault(key, []).append(msg)
    return groups


class EnrichmentWorker:
    def __init__(self, pool, extractor, embedder, producer, concurrency: int = 16):
        self.pool = pool
        self.extractor = extractor
        self.embedder = embedder
        self.producer = producer
        self.concurrency = concurrency
        self.counts: Counter = Counter()
        self.cost_usd = 0.0
        self._lock = threading.Lock()
        self._embed_lock = threading.Lock()
        self._delivery_errors: list[str] = []

    # ------------------------------------------------------------------ producing

    def _on_delivery(self, err, msg):
        if err is not None:
            with self._lock:
                self._delivery_errors.append(f"{msg.topic()}: {err}")

    def _produce(self, topic: str, key: str, value: dict) -> None:
        payload = json.dumps(value, ensure_ascii=False).encode()
        while True:
            try:
                self.producer.produce(
                    topic, key=key.encode(), value=payload, on_delivery=self._on_delivery
                )
                return
            except BufferError:
                self.producer.poll(0.5)

    def _dead_letter(self, msg, kind: str, error: str, event: dict | None) -> None:
        self._produce(
            TOPIC_DLQ,
            (event or {}).get("job_key") or "unknown",
            {
                "failed_at": datetime.now(UTC).isoformat(),
                "stage": "enrichment",
                "error_kind": kind,
                "error": error[:2000],
                "extractor_version": EXTRACTOR_VERSION,
                "source": {
                    "topic": msg.topic(),
                    "partition": msg.partition(),
                    "offset": msg.offset(),
                },
                "event": event,
                "raw_value": None if event else (msg.value() or b"").decode(errors="replace"),
            },
        )
        self._count(f"dlq_{kind}")

    def _count(self, name: str, cost: float = 0.0) -> None:
        telemetry.messages.add(1, {"result": name})
        with self._lock:
            self.counts[name] += 1
            self.cost_usd += cost

    # ------------------------------------------------------------------ processing

    def handle(self, msg) -> None:
        try:
            event = json.loads(msg.value())
            event_type, key = event["event_type"], event["job_key"]
        except (ValueError, TypeError, KeyError) as exc:
            self._dead_letter(msg, "bad_message", f"{type(exc).__name__}: {exc}", None)
            return

        if event_type == "closed":
            with self.pool.connection() as conn:
                store.mark_closed(conn, key, event.get("observed_at"))
            self._produce(TOPIC_OUT, key, {"event_type": "closed", "job_key": key})
            self._count("closed")
            return
        if event_type not in ("created", "updated") or not event.get("job"):
            self._dead_letter(msg, "bad_message", f"unexpected event_type {event_type!r}", event)
            return

        fingerprint = event["fingerprint"]
        with self.pool.connection() as conn:
            if store.already_enriched(conn, key, fingerprint, EXTRACTOR_VERSION):
                store.reopen(conn, key)
                self._count("skipped_duplicate")
                return

        job, company = event["job"], event["company"]
        text = html_to_text(job.get("description_html"))
        try:
            extraction, stats = self.extractor.extract(job, company["name"], text)
        except ExtractionError as exc:
            with self.pool.connection() as conn:
                store.log_call(
                    conn, key, fingerprint, EXTRACTOR_VERSION, exc.kind, exc.stats, str(exc)
                )
            self._count("llm_failed", exc.stats.cost_usd)
            self._dead_letter(msg, exc.kind, str(exc), event)
            return

        with self._embed_lock:  # one ONNX session shared by threads; keep it simple and safe
            [vector] = self.embedder.embed(
                [embedding_text(job["title"], company["name"], extraction)]
            )

        with self.pool.connection() as conn:  # one transaction: job row + call log
            store.upsert_job(conn, event, text, extraction, vector, stats, EXTRACTOR_VERSION)
            store.log_call(conn, key, fingerprint, EXTRACTOR_VERSION, "ok", stats)

        self._produce(
            TOPIC_OUT,
            key,
            {
                "event_type": "enriched",
                "job_key": key,
                "fingerprint": fingerprint,
                "extractor_version": EXTRACTOR_VERSION,
                "role_family": extraction.role_family,
                "seniority": extraction.seniority,
                "new_grad_friendly": extraction.new_grad_friendly,
            },
        )
        self._count("enriched", stats.cost_usd)

    def _handle_group(self, msgs: list) -> None:
        for msg in msgs:
            self.handle(msg)

    def process_batch(self, messages: list) -> None:
        """Process a batch concurrently (by job_key), then confirm every produced message.
        Any exception propagates: the caller must not commit offsets for this batch."""
        groups = group_by_key(messages)
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            for future in [pool.submit(self._handle_group, g) for g in groups.values()]:
                future.result()  # re-raises infrastructure errors
        remaining = self.producer.flush(60)
        if remaining or self._delivery_errors:
            errors, self._delivery_errors = self._delivery_errors, []
            raise DeliveryError(f"{remaining} undelivered; errors: {errors[:3]}")


# ---------------------------------------------------------------------- main loop


def run(args) -> int:
    from pgvector.psycopg import register_vector
    from psycopg_pool import ConnectionPool

    telemetry.setup("enrichment-worker")
    settings = load_settings()
    model = os.getenv("EXTRACTION_MODEL", "claude-haiku-5-5")

    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap,
            "group.id": GROUP_ID,
            "enable.auto.commit": False,  # we commit after the batch is safely stored
            "auto.offset.reset": "earliest",
            "max.poll.interval.ms": 900_000,  # a slow LLM batch must not get us kicked out
        }
    )
    producer = Producer(
        {
            "bootstrap.servers": settings.kafka_bootstrap,
            "enable.idempotence": True,
            "acks": "all",
            "compression.type": "zstd",
            "linger.ms": 50,
        }
    )
    pool = ConnectionPool(
        settings.postgres_dsn,
        min_size=2,
        max_size=args.concurrency + 2,
        configure=register_vector,
        open=True,
    )
    log.info("loading embedding model (first run downloads ~130 MB)...")
    worker = EnrichmentWorker(
        pool, Extractor(model=model), Embedder(), producer, concurrency=args.concurrency
    )

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    # Joining a consumer group can take a while (longer right after Kafka restarts), so the
    # idle timer must only start once Kafka has actually given us partitions to read.
    assigned = threading.Event()
    consumer.subscribe([TOPIC_IN], on_assign=lambda *_: assigned.set())
    log.info(
        "consuming %s as group %r with %s (%s), concurrency %d",
        TOPIC_IN,
        GROUP_ID,
        model,
        EXTRACTOR_VERSION,
        args.concurrency,
    )
    processed, idle_since, t0 = 0, time.monotonic(), time.monotonic()
    try:
        while not stop.is_set():
            if args.max_cost is not None and worker.cost_usd >= args.max_cost:
                log.warning(
                    "stopping: spent $%.2f, the --max-cost limit is $%.2f. Run again to continue.",
                    worker.cost_usd,
                    args.max_cost,
                )
                break
            want = args.batch_size
            if args.max_messages:
                want = min(want, args.max_messages - processed)
                if want <= 0:
                    break
            batch = [
                m
                for m in consumer.consume(num_messages=want, timeout=2.0)
                if not (m.error() and m.error().code() == KafkaError._PARTITION_EOF)
            ]
            for m in batch:
                if m.error():
                    raise RuntimeError(f"Kafka error: {m.error()}")
            if not batch:
                if not assigned.is_set():
                    idle_since = time.monotonic()
                    continue
                if args.until_idle and time.monotonic() - idle_since > args.idle_seconds:
                    log.info("no new messages for %ds; stopping", args.idle_seconds)
                    break
                continue

            worker.process_batch(batch)
            consumer.commit(asynchronous=False)
            processed += len(batch)
            idle_since = time.monotonic()
            c = worker.counts
            log.info(
                "%6d processed | enriched %d, duplicate %d, closed %d, dlq %d | $%.4f",
                processed,
                c["enriched"],
                c["skipped_duplicate"],
                c["closed"],
                sum(v for k, v in c.items() if k.startswith("dlq_")),
                worker.cost_usd,
            )
    finally:
        consumer.close()  # leaves the group cleanly; uncommitted work is redelivered
        producer.flush(30)
        pool.close()
        telemetry.shutdown()

    c = worker.counts
    per_1k = worker.cost_usd / c["enriched"] * 1000 if c["enriched"] else 0.0
    log.info(
        "done in %.0fs: %d messages, %d enriched, cost $%.4f ($%.2f per 1k jobs) | %s",
        time.monotonic() - t0,
        processed,
        c["enriched"],
        worker.cost_usd,
        per_1k,
        dict(c),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich job postings from Kafka with Claude.")
    parser.add_argument("--max-messages", type=int, help="stop after N messages (for tests)")
    parser.add_argument("--until-idle", action="store_true", help="exit when the topic is drained")
    parser.add_argument(
        "--max-cost",
        type=float,
        help="stop once this many dollars of LLM calls were made in this run (checked per batch)",
    )
    parser.add_argument("--idle-seconds", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--concurrency", type=int, default=16, help="LLM calls in flight")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S"
    )
    for noisy in ("httpx", "httpx2", "anthropic", "psycopg.pool"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
