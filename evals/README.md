# Evals

- `extraction/`: how accurately the enrichment worker extracts fields from postings.
  `make eval-sample` writes 100 random enriched jobs to `extraction/labels.jsonl`. You replace
  each `"?"` with the correct answer (null means "not stated"), then `make eval-score` prints
  per-field accuracy, skill precision/recall, and LLM cost per 1k jobs.
- `matching/`: how good the resume-to-job ranking is. `make match-sample` writes your top 25
  matches plus 25 random lower-ranked ones, shuffled and with the scores hidden. You mark each
  `fit` as `good` or `bad`, then `make match-score` prints precision@10, precision@25 and the
  baseline (share of good jobs among the lower-ranked sample).
