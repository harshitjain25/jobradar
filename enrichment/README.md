# Enrichment worker (Phase 2)

Reads job events from Kafka `jobs.raw`, has Claude pull structured facts out of each posting,
embeds it, and stores the result in `core.jobs` (Postgres + pgvector).

```bash
make enrich ARGS="--max-messages 50"   # try a small batch first and check the cost
make enrich                            # drain the topic (stops when idle)
make eval-sample                       # 100 random jobs -> evals/extraction/labels.jsonl
make eval-score                        # accuracy per field + cost per 1k jobs
```
Needs `ANTHROPIC_API_KEY` in `.env`. `EXTRACTION_MODEL` defaults to `claude-haiku-5-5`.

## What happens to one message

```
jobs.raw ──► parse JSON ──bad──────────────────────────────► jobs.dlq
               │
     closed ◄──┼──► created / updated
       │       │        │
  mark closed  │   already enriched (same job_key + fingerprint + extractor version)?
       │       │        ├─ yes ─► skip (no LLM call)
       │       │        └─ no ──► HTML → text ──► Claude (structured output, Pydantic)
       │       │                                     ├─ refusal / truncated / invalid ──► jobs.dlq
       │       │                                     └─ ok ──► embed (384-d) ──► upsert core.jobs
       ▼       ▼                                                                    │
                         jobs.enriched  ◄───────────────────────────────────────────┘
```
After a whole batch (64 messages) is written and every produced message is confirmed,
the consumer commits its offsets.

## Fields extracted (`schema.py`)
role_family, seniority, years_min/max, required_skills, preferred_skills, degree_min,
visa_sponsorship, remote_policy, countries, salary (min/max/currency/period),
new_grad_friendly, summary. Enum fields use fixed lists so they group cleanly in SQL.

## Design decisions

| Decision | Why |
|---|---|
| **Structured outputs + Pydantic** | The API is constrained to the JSON schema, and Pydantic validates it again on our side. A bad answer becomes a DLQ message, not a broken row. |
| **Validate the JSON ourselves, retry once** | The worker reads token usage and the stop reason before it validates, so a cut-off answer is logged as `truncated` with its real cost. A truncated or invalid answer is tried once more before it goes to the DLQ; in the first full run 2 of 26,011 jobs hit this, and both passed on a second try. |
| **Consumer-side dedupe** on `job_key + fingerprint + extractor_version` | Kafka delivers at least once, so the same message can come again. Re-processing costs one indexed lookup, not another LLM call. |
| **`extractor_version`** | When the prompt or schema changes, bump it, reset the consumer group to the start, and every job is re-extracted. Replay is the reason raw events stay in Kafka/S3. |
| **Commit after the batch** | A crash means some messages get processed again (and deduped), never lost. |
| **DLQ only for message problems** | A refusal or invalid output is about that message, so it goes to `jobs.dlq` with the reason and the pipeline keeps moving. If Postgres or Kafka is down, the worker stops and retries later instead of dumping every message into the DLQ. |
| **Concurrency by job_key** | Up to 16 LLM calls run in parallel, but events for the same job run in order. |
| **Haiku for bulk extraction, `effort: low`** | Reading a posting is a simple task. The small model at low effort is accurate enough, which the eval checks, at a fraction of the cost. Every call's tokens and cost land in `core.llm_calls`. |
| **Local embeddings (bge-small, fastembed)** | Free, no second API key, CPU only. 384 dimensions are enough for job similarity and resume matching. HNSW index for fast nearest-neighbour search. |
| **Skill alias map** | "Postgres", "postgresql" and "PostgreSQL" count as one skill on the dashboard. |

## Files
- `worker.py`: Kafka loop, batching, routing, DLQ, offset commits
- `extractor.py`: prompt, Claude call, cost and failure classification
- `schema.py`: the Pydantic model and skill normalization
- `html_text.py`: HTML to readable text
- `embedder.py`: text to vector
- `store.py`: Postgres queries
- `../evals/extraction/`: hand-label 100 jobs and score accuracy per field
