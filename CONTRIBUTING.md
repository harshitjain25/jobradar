# Contributing

Thanks for looking. JobRadar is a personal project that others are welcome to use and improve.

## Set up
Follow the Quickstart in the [README](README.md). Then:

```bash
uv run pre-commit install    # runs ruff on each commit
make test                    # Python and extension tests (smoke tests need `make up`)
```

## Before you open a pull request
- `uv run ruff check . && uv run ruff format --check .`
- `make test`
- Dashboard changes: `cd web && npm run lint && npx tsc --noEmit`
- Model changes: `make dbt`
- One topic per pull request, with a short note on how you checked it.

## Good first contributions
- **Add a job board.** A fetcher and a normalizer in `ingestion/collector/boards.py`, plus a
  test with a small sample response in `tests/unit/test_boards.py`.
- **Add companies.** Edit `ingestion/seed/companies.csv`, then run `make validate-seeds`.
- **Teach the extension a new field.** Add a rule in `extension/src/fill.js` and a test in
  `extension/test/fill.test.js`.

## Rules that will not change
- Public job-board APIs only. No scraping behind logins, no CAPTCHA bypassing.
- The extension never submits a form and never fills demographic questions.
- Generated application text must pass the grounding checks; do not weaken them.
- No secrets, resumes or personal data in commits.
