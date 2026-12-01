# Agent (Phases 4 to 6): matching, tailored packages, applications

The personal side of JobRadar. Everything here works for one user and one active resume.

## Resume (`resume.py`)
PDF → text (pypdf) → Claude structures it into a `ResumeProfile` (experience, bullets, skills,
years, level) → embedded with the same model as the jobs → `core.resumes`.
The text is also stored as numbered lines; those numbers are how generated text cites evidence.

## Matching (`matching.py`)
1. **Postgres** removes jobs that cannot fit (country, role, level, "does not sponsor") and
   returns the 400 nearest by embedding distance (pgvector, cosine).
2. **Python** re-scores them and builds the explanation:

| Signal | Weight | Meaning |
|---|---|---|
| similarity | 45 | how close the job text is to the resume |
| skills | 35 | share of the job's required skills found in the resume |
| level | 20 | your years of experience against what the job asks |

No LLM call is needed to rank, so matches are free and take about 0.3 seconds.
Quality is measured with `make match-sample` / `make match-score` (precision@10).

## Tailored package (`tailor.py`) and the grounding check (`grounding.py`)
For a saved job, Claude Sonnet writes tailored bullets, a cover letter and answers to common
questions. **Every statement about the candidate must cite resume line numbers.** Then two
independent checks run, and every flag is shown to the user next to the text:

| Check | How | Catches |
|---|---|---|
| Code check | plain Python, repeatable | no citation, a number that is not in the cited lines, a technology that is not in the resume, a bullet whose wording drifted from its source |
| Second model | Claude Haiku reads each claim beside its cited lines | meaning changes: "worked on" turned into "led", added scope or outcomes |

Nothing is rewritten silently. A package costs about $0.03 and takes about 25 seconds.

## Applications (`applications.py`)
A saved job moves through `saved → applied → interview → offer / rejected`.
Status changes use the **transactional outbox** pattern: the status and an event row are
written in one transaction, then a relay publishes unpublished events to the Kafka topic
`applications.events` and marks them. If Kafka is down the change still succeeds and the event
goes out later. Jobs applied to more than 10 days ago with no news are marked for follow-up.

## Privacy
The resume PDF, the profile and the applications stay in your local Postgres. Only the resume
text and the job posting text are sent to the Claude API, to parse the resume and to write and
verify a package.
