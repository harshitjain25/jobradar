"""Publish job events to Kafka.

Delivery guarantee: at-least-once. We only record a job as "seen" in Postgres after Kafka
has confirmed every message for that board. If we crash in between, the next run sends the
same events again, so consumers must be idempotent (dedupe on job_key + fingerprint).
"""

import json
import threading

from confluent_kafka import KafkaError, Message, Producer


class PublishError(Exception):
    pass


class JobEventPublisher:
    """One shared producer (thread-safe) for the whole run."""

    def __init__(self, bootstrap: str, topic: str):
        self.topic = topic
        self.producer = Producer(
            {
                "bootstrap.servers": bootstrap,
                "acks": "all",  # wait until the broker has durably written it
                "enable.idempotence": True,  # broker drops duplicates caused by our retries
                "compression.type": "zstd",  # job descriptions are wordy and compress well
                "linger.ms": 50,  # batch messages for up to 50 ms -> fewer, bigger requests
            }
        )

    def batch(self) -> "Batch":
        return Batch(self)

    def close(self) -> None:
        self.producer.flush(60)


class Batch:
    """The events for one board. Tracks its own deliveries so errors are attributed correctly."""

    def __init__(self, publisher: JobEventPublisher):
        self._p = publisher
        self._pending = 0
        self._errors: list[str] = []
        self._lock = threading.Lock()
        self.sent = 0

    def _on_delivery(self, err: KafkaError | None, msg: Message) -> None:
        with self._lock:
            self._pending -= 1
            if err is not None:
                self._errors.append(f"{msg.key()!r}: {err}")

    def publish(self, key: str, event: dict) -> None:
        value = json.dumps(event, ensure_ascii=False).encode("utf-8")
        with self._lock:
            self._pending += 1
        while True:
            try:
                # Key = job_key: every event for one job lands on the same partition,
                # so consumers see created -> updated -> closed in order.
                self._p.producer.produce(
                    self._p.topic, key=key.encode(), value=value, on_delivery=self._on_delivery
                )
                break
            except BufferError:
                self._p.producer.poll(0.5)  # local queue full: let it drain, then retry
        self._p.producer.poll(0)
        self.sent += 1

    def wait(self, timeout: float = 120) -> None:
        """Block until this board's messages are confirmed; raise if any failed."""
        if self.sent:
            self._p.producer.flush(timeout)
        with self._lock:
            errors, pending = list(self._errors), self._pending
        if pending:
            errors.append(f"{pending} message(s) unconfirmed after {timeout}s")
        if errors:
            raise PublishError("; ".join(errors[:5]))
