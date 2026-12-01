# Design decisions

Short answers to "why did you build it this way?", with the trade-off each choice accepts.
Useful for interviews and for anyone deciding whether to change something.

## Pipeline

**Why Kafka and not a queue such as SQS, or no queue at all?**
Three things a log gives that a queue does not: *replay* (when the extraction prompt changes,
bump `extractor_version`, reset the consumer group and re-process every posting), *more than one
reader* of the same events (enrichment today, anything else later, each with its own offset),
and *ordering per job* (messages are keyed by `job_key`, so "created" is always handled before
"closed"). The cost is running a broker. For a single user this is more machinery than needed,
which is why a Postgres-only "lite mode" is on the roadmap; the code already separates
transport from logic so both can share it.

**How do you avoid losing or duplicating postings?**
At-least-once delivery plus idempotent consumers. The collector records new state in Postgres
only after Kafka confirms the publish, so a crash means "send again", never "lost". The worker
commits offsets only after a batch is stored, and skips anything already enriched with the same
`job_key + fingerprint + extractor_version`, so a re-delivery costs one indexed lookup instead
of an LLM call.

**What happens to a message that cannot be processed?**
It goes to the `jobs.dlq` topic with the reason and the original event, and the pipeline keeps
moving. Only *message* problems go there (a refusal, invalid output). If Postgres or Kafka is
down the worker stops instead, because dead-lettering 26,000 good messages during an outage
would be worse than waiting.

**A real bug this design caught.** Kafka's default 7-day retention deleted every message while
the stack sat idle for three weeks. Nothing was lost: `make collect ARGS="--republish"` re-read
the source of truth (the job boards) and the dedupe made it safe. Retention is now 30 days.

**Why keep the raw responses in S3?**
So anything can be rebuilt from what the boards actually returned, including fields nobody
extracts today. Storage is cheap; re-collecting history is impossible.

## AI

**Why a small model for extraction and a larger one for writing?**
Reading a posting into a fixed schema is easy and happens 26,000 times, so it uses Claude Haiku
at low effort: $0.59 per 1,000 jobs. Writing a cover letter is hard and happens a few times a
day, so it uses Claude Sonnet: about $0.03 per package. Every call's tokens, cost and latency
are logged, so these are measured numbers.

**How do you know the extraction is right?**
The output is constrained to a JSON schema and validated again with Pydantic. Accuracy is
measured against 100 hand-labeled postings, with the model's answers hidden while labeling
(`make eval-sample`, `make eval-score`). Without that number, "it works" is a guess.

**How do you stop the model inventing experience?**
Three layers, none of which trusts the writer:
1. The writer must cite resume line numbers for every statement about the candidate.
2. A code-only check verifies the citations: every number must be in the cited lines, every
   technology named must be in the resume, and a rewritten bullet must share most of its
   wording with its source. Deterministic, free, repeatable.
3. A different model reads each claim beside its cited lines and flags meaning changes that
   word matching cannot see ("worked on" becoming "led").
Flags are shown to the user beside the text. Nothing is silently rewritten, because a tool that
quietly edits your application is one you cannot trust.

**Why "hybrid" matching instead of only embeddings?**
Embeddings find the right *kind* of job but cannot tell a new-grad role from a staff role in
the same field, or see that one required skill is missing. So Postgres applies hard filters and
returns the 400 nearest jobs by vector distance, then code re-scores them with skill coverage
and level fit. This also makes every match explainable ("you have 5 of 6 required skills; it
asks for 3+ years") without an LLM call.

**Why local embeddings?**
bge-small runs on a CPU, costs nothing, needs no second API key, and 384 dimensions is enough
to separate job families. The trade-off is lower quality than a large hosted model.

## Data

**Why dbt on top of the same Postgres?**
The dashboard's queries (percentiles, monthly shares, roll-ups) are computed once per build into
small indexed tables, and every table has tests that run in CI. The API stays thin: it reads
tables, it does not compute.

**Why shares instead of counts over time?**
Only postings still open when first collected are visible, so older months are undercounted.
"Share of that month's postings" is comparable across months; a raw count is not. The dashboard
also warns when a filter matches fewer than 30 postings.

**Why an outbox for application events?**
A status change must update the tracker *and* publish an event. Doing both directly can leave
them disagreeing if one fails. Instead the status and an event row are written in one
transaction, and a relay publishes unpublished rows and marks them. Kafka can be down and the
tracker still works.

## Product and safety

**Why does the extension never submit?**
An application is a statement made in your name. The tool prepares; the person decides. The
extension has no code path that submits a form, and a test asserts it. It also never fills
demographic questions, never overwrites what you typed, and only talks to `localhost`.

**Why only public job-board APIs?**
Greenhouse, Lever and Ashby publish JSON endpoints meant for this. No logins, no CAPTCHA
bypassing, polite rate limits, an identifying User-Agent.

## Operations

**What would you watch in production?**
Consumer lag (is the worker keeping up), hours since the last collection (is the data fresh),
jobs waiting for enrichment (is anything stuck), LLM cost and failure rate, and API latency.
All five are on the Grafana dashboard. Lag is read from Kafka itself rather than reported by the
worker, so it still shows when the worker is down.

**What did you do about cloud cost?**
No NAT gateway, Kafka on one EC2 instance instead of MSK, Graviton, and the worker as a daily
scheduled task. The honest total is about $80 a month if left running; the budget alert and
`terraform destroy` exist because most of the time it should not be.

## What I would do next
- Lite mode: Postgres only, no Kafka or S3, for people who just want to use it.
- HTTPS and a real login for the deployed dashboard.
- Custom dropdown support in the extension.
- A larger labeled set, and tracking accuracy per `extractor_version`.
