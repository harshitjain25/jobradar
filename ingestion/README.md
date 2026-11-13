# ingestion

Collects job postings from public Greenhouse, Lever and Ashby job boards. Raw responses go to S3, and change events go to Kafka.

## Commands

```bash
make migrate                          # create/update the tables (safe to rerun)
make seed                             # load seed/companies.csv into core.companies
make collect                          # collect every active board once
make collect ARGS="--limit 5"         # just a few boards
make collect ARGS="--company stripe"  # one board
make test-unit                        # unit tests (no services needed)
```

## How a run works

```
for each company (8 at a time, async):
  fetch board JSON ── retries: 1s, 2s, 4s + jitter; honours Retry-After; 404 = give up
  normalize       ── 3 different JSON shapes -> one NormalizedJob
  save raw        ── s3://jobradar-raw/raw/ats=<ats>/board=<slug>/dt=<date>/<run_id>.json.gz
  diff            ── compare each job's fingerprint with last run's (core.job_postings_state)
                     new -> created, different -> updated, missing -> closed
  publish         ── Kafka topic jobs.raw, key = job_key, wait for broker confirmation
  record state    ── one Postgres transaction, only AFTER Kafka confirmed
log the run       ── core.ingestion_runs (status, counts, per-board errors)
```

## Design decisions

| Decision | Why |
|---|---|
| **Fingerprint** = sha256 of title, locations, department, type, workplace, pay, description | Detects real changes. Timestamps are excluded because boards bump them without changing anything a candidate would notice |
| **Only changes go to Kafka** | About 26k jobs exist, but only a few hundred change per day. A rerun with nothing new sends 0 messages |
| **State is written after Kafka confirms** | **At-least-once delivery.** A crash in between means the events are resent next run, never lost. Consumers dedupe on `job_key` + `fingerprint` |
| **Kafka key = `job_key`** | All events for one job go to the same partition, so they're read in order (created → updated → closed) |
| **Idempotent producer, `acks=all`** | The broker drops duplicates caused by network retries, and a message counts as sent only once it's durably written |
| **Mass-close guard** | If a board with 10 or more open jobs suddenly returns 0, it's treated as an API glitch and nothing is closed |
| **Raw snapshot every run** | Lets the AI step be replayed later over history without fetching again, and shows how postings changed over time |
| **One board failing doesn't stop the run** | The error is logged per board and the run is marked `partial` |

## Files

- `collector/boards.py`: fetch with retries, plus one normalizer per ATS
- `collector/models.py`: `Company`, `NormalizedJob`, `job_key`, `fingerprint`
- `collector/changes.py`: pure diff logic (fully unit-tested)
- `collector/storage.py`: S3 writer
- `collector/publisher.py`: Kafka producer with per-board delivery tracking
- `collector/state.py`: Postgres reads and writes
- `collector/run.py`: the command that ties it together
- `scripts/validate_companies.py`: checks seed slugs against the live APIs
