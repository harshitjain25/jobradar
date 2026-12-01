# Monitoring (Phase 7): OpenTelemetry → Prometheus + Jaeger → Grafana

Optional. The pipeline runs the same without it.

```bash
make obs-up      # then add OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 to .env
```
| Tool | URL | Use it for |
|---|---|---|
| Grafana | http://localhost:3001 | The "JobRadar pipeline" dashboard (opens by default) |
| Prometheus | http://localhost:9090 | Ad-hoc metric queries |
| Jaeger | http://localhost:16686 | One trace per API request |

```
collector ─┐
worker ────┼─ OTLP ─► OTel Collector ─┬─► Prometheus ─► Grafana
API ───────┘                          └─► Jaeger
Kafka ──► kafka-exporter ─────────────────► Prometheus
```

## What the dashboard answers
| Question | Panel | Source |
|---|---|---|
| Is the worker keeping up? | Consumer lag | kafka-exporter: `kafka_consumergroup_lag` |
| Is the data fresh? | Hours since last collection | API gauge, from `core.ingestion_runs` |
| Is anything stuck? | Jobs waiting for enrichment, events not yet sent to Kafka | API gauges |
| What is the LLM costing? | Spend (24 h), spend per hour by purpose | `core.llm_calls`, `jobradar_llm_cost_usd` |
| Is the LLM slow or failing? | Latency p50/p95, calls by outcome | `jobradar_llm_latency`, `jobradar_llm_calls` |
| Is the API healthy? | Requests per second and p95 latency by route | FastAPI auto-instrumentation |

## Decisions worth knowing
- **One switch.** With `OTEL_EXPORTER_OTLP_ENDPOINT` unset, `common/telemetry.py` does nothing,
  so tests and a first-time setup need no monitoring stack.
- **Every LLM call is measured in one place** (`enrichment/store.log_call`): the same call
  writes the audit row in Postgres and the metrics.
- **Totals come from the database, rates from counters.** The collector and worker are
  short-lived, and a counter from a 30-second process is too short for a rate. So "spend in
  24 h" and freshness are gauges the API computes from Postgres.
- **Consumer lag comes from Kafka itself** (kafka-exporter), not from the worker, so it is
  still reported when the worker is down, which is exactly when it matters.
