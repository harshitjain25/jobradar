# Evals

- `extraction/`: how accurately the enrichment worker extracts fields from postings.
  `make eval-sample` writes 100 random enriched jobs to `extraction/labels.jsonl`. You replace
  each `"?"` with the correct answer (null means "not stated"), then `make eval-score` prints
  per-field accuracy, skill precision/recall, and LLM cost per 1k jobs.
- Resume-matching eval (precision@10) comes in Phase 4.
