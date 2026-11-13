# ingestion

**Phase 0 (done):** the company seed list.

- `seed/candidates.csv` lists companies we *think* are on Greenhouse, Lever or Ashby. Edit this file to add companies.
- `scripts/validate_companies.py` calls each board's public API and writes the ones that respond to `seed/companies.csv`, along with the number of open jobs.
- Run it with `make validate-seeds` (or `python3 ingestion/scripts/validate_companies.py`).

To find a company's board slug, open their careers page and look at the application link:
`boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`.

**Phase 1 (next):** fetchers that pull full job details, write raw JSON to S3/MinIO, and publish new or changed postings to the `jobs.raw` Kafka topic.
