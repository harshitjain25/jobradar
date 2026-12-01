## What this changes

## How I checked it
- [ ] `make test`
- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] If the dashboard changed: `npm run lint` and `npx tsc --noEmit` in `web/`
- [ ] If models changed: `make dbt`
