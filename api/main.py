"""JobRadar API:  uvicorn api.main:app --reload --port 8000   (interactive docs at /docs)

Read-only endpoints for the dashboard. They read the tables dbt builds in the `analytics`
schema, so the heavy lifting (joins, percentiles, roll-ups) is done once by `make dbt`,
not on every page load.
"""

import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Literal, get_args

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool

from common import telemetry
from enrichment.schema import RoleFamily, Seniority
from ingestion.collector.config import load_settings

from . import apply, metrics, queries
from .deps import Conn, db  # noqa: F401  (db is re-exported for tests)

Level = Literal["new_grad_friendly", *get_args(Seniority)]
Visa = Literal["sponsors", "not_ruled_out"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    from pgvector.psycopg import register_vector

    app.state.pool = ConnectionPool(
        load_settings().postgres_dsn, min_size=1, max_size=8, configure=register_vector, open=True
    )
    metrics.register(app.state.pool)
    yield
    app.state.pool.close()
    telemetry.shutdown()


telemetry.setup("api")  # before the app is created, so request tracing can attach to it
app = FastAPI(title="JobRadar API", version="0.6.0", lifespan=lifespan)
app.include_router(apply.router)
if telemetry.enabled():
    # One span per request, with route, status and duration, sent to the collector.
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="/health")
ALLOWED_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
API_TOKEN = os.getenv("JOBRADAR_API_TOKEN", "")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ALLOWED_ORIGINS),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def block_cross_site_writes(request: Request, call_next):
    """The API has no login and listens on localhost, so any website open in the same browser
    could try to send it a request. Browsers attach an Origin header to those requests;
    writes are only accepted from the dashboard and from our browser extension."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        if origin not in ALLOWED_ORIGINS and not origin.startswith("chrome-extension://"):
            return JSONResponse({"detail": "Requests from this site are not allowed."}, 403)
    # Deployed copies set JOBRADAR_API_TOKEN: then every /api call must carry it.
    # Locally it is unset and this check is skipped.
    if API_TOKEN and request.url.path.startswith("/api") and request.method != "OPTIONS":
        sent = request.headers.get("authorization", "")
        if not secrets.compare_digest(sent, f"Bearer {API_TOKEN}"):
            return JSONResponse({"detail": "Missing or wrong API token."}, 401)
    return await call_next(request)


class JobFilters:
    """The filters every job-based endpoint accepts. FastAPI rejects unknown values (422)."""

    def __init__(
        self,
        role_family: RoleFamily | None = None,
        level: Level | None = None,
        us_only: bool = False,
        visa: Visa | None = None,
    ):
        self.where, self.params = queries.job_filters(role_family, level, us_only, visa)


Filters = Annotated[JobFilters, Depends()]


@app.get("/health")
def health(conn: Conn):
    conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/api/meta")
def meta(conn: Conn):
    """Role families with open-job counts, the level choices, and how fresh the data is."""
    return {
        **queries.meta(conn),
        "levels": list(get_args(Level)),
    }


@app.get("/api/overview")
def overview(conn: Conn, f: Filters):
    return queries.overview(conn, f.where, f.params)


@app.get("/api/skills")
def skills(
    conn: Conn,
    f: Filters,
    days: Annotated[int, Query(ge=7, le=180)] = 30,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    required_only: bool = True,
):
    """Top skills in the last `days` days compared with the `days` before."""
    return queries.top_skills(conn, f.where, f.params, days, limit, required_only)


@app.get("/api/skills/trend")
def skill_trend(
    conn: Conn,
    skill: Annotated[str, Query(min_length=1, max_length=60)],
    role_family: RoleFamily | None = None,
    months: Annotated[int, Query(ge=2, le=24)] = 12,
):
    return queries.skill_trend(conn, skill, role_family, months)


@app.get("/api/salaries")
def salaries(conn: Conn, role_family: RoleFamily | None = None):
    """Yearly pay in USD (25th/50th/75th percentile) by seniority, open US postings."""
    return queries.salary_bands(conn, role_family)


@app.get("/api/companies")
def companies(
    conn: Conn,
    role_family: RoleFamily | None = None,
    sort: Literal["new_grad", "sponsors", "open_jobs"] = "new_grad",
    limit: Annotated[int, Query(ge=1, le=100)] = 15,
):
    return queries.companies(conn, role_family, sort, limit)


@app.get("/api/sponsorship")
def sponsorship(conn: Conn):
    return queries.sponsorship(conn)


@app.get("/api/jobs")
def jobs(
    conn: Conn,
    f: Filters,
    skill: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Newest matching postings, optionally only those that mention one skill."""
    return queries.latest_jobs(conn, f.where, f.params, skill, limit)
