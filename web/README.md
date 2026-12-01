# Dashboard (Phase 3): Next.js

One page that answers job-market questions such as "what are the top skills for new-grad
data engineering jobs, and how has that changed?"

```bash
make api        # in one terminal
make web        # in another, then open http://localhost:3000
```

- **Filters** (period, role, level, US only) sit in one row and drive the sections below.
  Each section's subtitle says exactly which filters it uses.
- **Most requested skills**: bars for the current period, a dot for the period before.
  Select a skill to see its monthly trend and the newest jobs that ask for it.
- **Pay by level**, **Companies hiring** and **Visa sponsorship by role** read the dbt marts.

## How it is built
- `app/page.tsx`: the page and its filter state.
- `lib/api.ts`: response types and `useApi`, a small fetch hook that cancels outdated
  requests and keeps the previous data on screen while new data loads.
- `components/`: the charts, drawn with plain HTML, CSS and SVG (no chart library).
- `next.config.ts`: forwards `/api/*` to FastAPI (`API_URL`, default `http://localhost:8000`).
- Light and dark mode follow the system setting.
