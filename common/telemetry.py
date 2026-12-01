"""Metrics and traces with OpenTelemetry.

Everything here is a no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set (for example
http://localhost:4318 after `make obs-up`). So the pipeline runs the same with or without the
monitoring stack, and tests never need it.

Path of a measurement:  this process -> OTel Collector (OTLP/HTTP) -> Prometheus -> Grafana
Path of a trace:        this process -> OTel Collector -> Jaeger
"""

import os

from opentelemetry import metrics, trace

_ready = False


def enabled() -> bool:
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))


def setup(service_name: str) -> None:
    """Call once at process start. Safe to call again; does nothing when telemetry is off."""
    global _ready
    if _ready or not enabled():
        return
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": service_name})
    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10_000)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(tracer_provider)
    _ready = True


def shutdown() -> None:
    """Flush what is still buffered. Short-lived processes (the collector) must call this."""
    if not _ready:
        return
    metrics.get_meter_provider().shutdown()
    trace.get_tracer_provider().shutdown()


meter = metrics.get_meter("jobradar")
tracer = trace.get_tracer("jobradar")

# ---- LLM usage: one set of instruments shared by enrichment, resume parsing and tailoring
llm_calls = meter.create_counter("jobradar_llm_calls", description="LLM calls by outcome")
llm_cost = meter.create_counter("jobradar_llm_cost_usd", description="LLM spend in US dollars")
llm_tokens = meter.create_counter("jobradar_llm_tokens", description="Tokens in and out")
llm_latency = meter.create_histogram(
    "jobradar_llm_latency",
    unit="s",
    description="Seconds per LLM call (including retries)",
    explicit_bucket_boundaries_advisory=[0.5, 1, 2, 3, 5, 8, 13, 21, 34, 60],
)

# ---- pipeline
messages = meter.create_counter("jobradar_messages", description="Kafka messages by result")
jobs_collected = meter.create_counter("jobradar_jobs_collected", description="Collector diff")
boards = meter.create_counter("jobradar_boards", description="Boards fetched, by result")


def record_llm(purpose: str, status: str, stats) -> None:
    """stats is a CallStats (model, tokens, cost, latency)."""
    labels = {"purpose": purpose, "model": stats.model}
    llm_calls.add(1, {**labels, "status": status})
    llm_cost.add(stats.cost_usd, labels)
    llm_tokens.add(stats.input_tokens, {**labels, "direction": "input"})
    llm_tokens.add(stats.output_tokens, {**labels, "direction": "output"})
    llm_latency.record(stats.latency_ms / 1000, labels)
