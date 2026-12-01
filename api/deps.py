"""Shared FastAPI dependencies: a pooled database connection and lazily created helpers."""

import threading
from typing import Annotated

from fastapi import Depends, Request

_lock = threading.Lock()


def db(request: Request):
    """One pooled connection per request. Endpoints are plain `def`, so FastAPI runs them
    in a thread pool and the blocking database driver does not stall the event loop."""
    with request.app.state.pool.connection() as conn:
        yield conn


def embedder(request: Request):
    """The embedding model takes a few seconds to load, so it is created on first use."""
    with _lock:
        if getattr(request.app.state, "embedder", None) is None:
            from enrichment.embedder import Embedder

            request.app.state.embedder = Embedder()
    return request.app.state.embedder


def llm(request: Request):
    with _lock:
        if getattr(request.app.state, "llm", None) is None:
            import os

            from agent.llm import DEFAULT_MODEL, StructuredLLM

            request.app.state.llm = StructuredLLM(os.getenv("TAILORING_MODEL", DEFAULT_MODEL))
    return request.app.state.llm


def producer(request: Request):
    with _lock:
        if getattr(request.app.state, "producer", None) is None:
            from confluent_kafka import Producer

            from ingestion.collector.config import load_settings

            request.app.state.producer = Producer(
                {
                    "bootstrap.servers": load_settings().kafka_bootstrap,
                    "enable.idempotence": True,
                    "acks": "all",
                    "message.timeout.ms": 8000,  # fail fast when Kafka is down
                }
            )
    return request.app.state.producer


Conn = Annotated[object, Depends(db)]
