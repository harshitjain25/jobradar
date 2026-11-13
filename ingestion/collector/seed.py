"""Load ingestion/seed/companies.csv into core.companies (safe to rerun)."""

import csv
from pathlib import Path

import psycopg

from .config import load_settings

SEED_FILE = Path(__file__).resolve().parents[1] / "seed" / "companies.csv"


def main() -> None:
    with open(SEED_FILE, newline="") as f:
        rows = [(r["name"], r["ats"], r["board_slug"]) for r in csv.DictReader(f)]
    with psycopg.connect(load_settings().postgres_dsn) as conn:
        conn.cursor().executemany(
            """
            INSERT INTO core.companies (name, ats, board_slug) VALUES (%s, %s, %s)
            ON CONFLICT (ats, board_slug) DO UPDATE SET name = EXCLUDED.name, active = TRUE
            """,
            rows,
        )
        (total,) = conn.execute("SELECT count(*) FROM core.companies WHERE active").fetchone()
    print(f"Upserted {len(rows)} companies; {total} active in core.companies.")


if __name__ == "__main__":
    main()
