"""Fetch a company's job board and convert it to NormalizedJob objects.

Each ATS returns a different JSON shape. The normalize_* functions are pure
(dict in, list out) so they are easy to unit test with small fixtures.
"""

import asyncio
import html
import logging
import random
from datetime import UTC, datetime

import httpx

from .models import Company, NormalizedJob

log = logging.getLogger(__name__)

BOARD_URLS = {
    # content=true includes the full description in the list call (one request per board)
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true",
}

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class BoardNotFound(Exception):
    """404: the board no longer exists. Permanent, so never retried."""


class BoardFetchError(Exception):
    """Gave up after retries."""


# --------------------------------------------------------------------------- fetching


async def fetch_board(
    client: httpx.AsyncClient, company: Company, attempts: int = 4
) -> dict | list:
    """GET the board's JSON, retrying temporary failures with exponential backoff + jitter."""
    url = BOARD_URLS[company.ats].format(slug=company.board_slug)
    last_error = "unknown"
    for attempt in range(1, attempts + 1):
        try:
            resp = await client.get(url)
            if resp.status_code == 404:
                raise BoardNotFound(company.label)
            if resp.status_code in RETRYABLE_STATUS:
                last_error = f"HTTP {resp.status_code}"
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else None
            else:
                resp.raise_for_status()
                return resp.json()
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            delay = None
        if attempt < attempts:
            # 1s, 2s, 4s... plus up to 1s random jitter so retries don't all fire together
            delay = delay if delay is not None else 2 ** (attempt - 1) + random.random()
            log.warning(
                "%s attempt %d failed (%s), retrying in %.1fs",
                company.label,
                attempt,
                last_error,
                delay,
            )
            await asyncio.sleep(delay)
    raise BoardFetchError(f"{company.label}: {last_error}")


# --------------------------------------------------------------------------- normalizing


def _ms_to_iso(ms) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).isoformat()


def _clean(s) -> str | None:
    s = (s or "").strip() if isinstance(s, str) else s
    return s or None


def normalize_greenhouse(payload: dict) -> list[NormalizedJob]:
    jobs = []
    for j in payload.get("jobs", []):
        departments = j.get("departments") or []
        jobs.append(
            NormalizedJob(
                external_id=str(j["id"]),
                title=j["title"].strip(),
                locations=[n] if (n := _clean((j.get("location") or {}).get("name"))) else [],
                department=_clean(departments[0]["name"]) if departments else None,
                url=j.get("absolute_url"),
                apply_url=j.get("absolute_url"),
                posted_at=j.get("first_published"),
                updated_at=j.get("updated_at"),
                # Greenhouse returns HTML with its tags escaped (&lt;p&gt;), so unescape once.
                description_html=html.unescape(j.get("content") or ""),
            )
        )
    return jobs


def _lever_salary(r: dict | None) -> str | None:
    if not r or r.get("min") is None:
        return None
    interval = (r.get("interval") or "").replace("-", " ")
    return f"{r.get('currency', '')} {r['min']:,}–{r.get('max', r['min']):,} {interval}".strip()


def normalize_lever(payload: list) -> list[NormalizedJob]:
    jobs = []
    for j in payload:
        cats = j.get("categories") or {}
        # Lever splits the description: intro, then titled lists (Requirements...), then extra.
        parts = [j.get("description") or ""]
        for lst in j.get("lists") or []:
            parts.append(f"<h3>{lst.get('text', '')}</h3><ul>{lst.get('content', '')}</ul>")
        parts.append(j.get("additional") or "")
        workplace = _clean(j.get("workplaceType"))
        locations = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        jobs.append(
            NormalizedJob(
                external_id=j["id"],
                title=j["text"].strip(),
                locations=[loc.strip() for loc in locations if loc],
                department=_clean(cats.get("team") or cats.get("department")),
                employment_type=_clean(cats.get("commitment")),
                workplace_type=workplace,
                is_remote=(workplace == "remote") if workplace else None,
                url=j.get("hostedUrl"),
                apply_url=j.get("applyUrl"),
                posted_at=_ms_to_iso(j.get("createdAt")),
                compensation_text=_lever_salary(j.get("salaryRange")),
                description_html="".join(parts),
            )
        )
    return jobs


def normalize_ashby(payload: dict) -> list[NormalizedJob]:
    jobs = []
    for j in payload.get("jobs", []):
        if j.get("isListed") is False:  # hidden postings
            continue
        comp = (j.get("compensation") or {}).get("compensationTierSummary")
        locations = [j.get("location")] + [
            s.get("location") for s in j.get("secondaryLocations") or []
        ]
        jobs.append(
            NormalizedJob(
                external_id=j["id"],
                title=j["title"].strip(),
                locations=[loc.strip() for loc in locations if loc],
                department=_clean(j.get("department")),
                employment_type=_clean(j.get("employmentType")),
                workplace_type=_clean(j.get("workplaceType")),
                is_remote=j.get("isRemote"),
                url=j.get("jobUrl"),
                apply_url=j.get("applyUrl"),
                posted_at=j.get("publishedAt"),
                compensation_text=_clean(comp),
                description_html=j.get("descriptionHtml") or "",
            )
        )
    return jobs


NORMALIZERS = {
    "greenhouse": normalize_greenhouse,
    "lever": normalize_lever,
    "ashby": normalize_ashby,
}


def normalize(company: Company, payload) -> list[NormalizedJob]:
    jobs = NORMALIZERS[company.ats](payload)
    # A board can list the same id twice (rare, but seen in the wild); keep the first.
    seen, unique = set(), []
    for job in jobs:
        if job.external_id not in seen:
            seen.add(job.external_id)
            unique.append(job)
    return unique
