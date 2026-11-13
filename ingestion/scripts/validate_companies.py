"""Check every candidate company against its public job-board API.

Reads  ingestion/seed/candidates.csv  (name,ats,board_slug)
Writes ingestion/seed/companies.csv   (name,ats,board_slug,open_jobs) — only boards that respond.

Board slugs change when companies switch ATS, so rerun this every few weeks.
Standard library only, so it runs before the project env is set up.
"""

import csv
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parents[1] / "seed"
DELAY_SECONDS = 0.3  # be polite: these are free public APIs
USER_AGENT = "JobRadar/0.1 (personal job-search project)"

ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
}


def count_jobs(ats: str, payload) -> int:
    if ats == "greenhouse":
        return len(payload.get("jobs", []))
    if ats == "lever":
        return len(payload) if isinstance(payload, list) else 0
    if ats == "ashby":
        return len(payload.get("jobs", []))
    raise ValueError(ats)


def check(ats: str, slug: str, attempts: int = 2):
    """Return the number of open jobs, or None if the board doesn't exist."""
    req = urllib.request.Request(
        ENDPOINTS[ats].format(slug=slug), headers={"User-Agent": USER_AGENT}
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return count_jobs(ats, json.load(resp))
        except urllib.error.HTTPError:
            return None  # 404 etc.: board doesn't exist, retrying won't help
        except (OSError, json.JSONDecodeError):
            # timeouts / connection resets (OSError covers socket.timeout and URLError)
            if attempt + 1 < attempts:
                time.sleep(2)
    return None


def main() -> int:
    with open(SEED_DIR / "candidates.csv", newline="") as f:
        candidates = list(csv.DictReader(f))

    valid, dead = [], []
    for i, row in enumerate(candidates, 1):
        n = check(row["ats"], row["board_slug"])
        status = "dead" if n is None else f"{n} jobs"
        print(f"[{i:>3}/{len(candidates)}] {row['ats']:<10} {row['board_slug']:<24} {status}")
        if n:
            valid.append({**row, "open_jobs": n})
        else:
            dead.append(row)
        time.sleep(DELAY_SECONDS)

    valid.sort(key=lambda r: (r["ats"], r["name"].lower()))
    with open(SEED_DIR / "companies.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "ats", "board_slug", "open_jobs"])
        w.writeheader()
        w.writerows(valid)

    total = sum(r["open_jobs"] for r in valid)
    print(f"\n{len(valid)} live boards, {total:,} open jobs. {len(dead)} dead/empty:")
    for r in dead:
        print(f"  - {r['name']} ({r['ats']}/{r['board_slug']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
