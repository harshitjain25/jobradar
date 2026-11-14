"""Pick N random enriched jobs and write a labeling file:  python -m evals.extraction.sample

Each line of evals/extraction/labels.jsonl holds the posting text and a "label" object whose
fields start as "?" (= not labeled yet). You read the posting and replace each "?" with the
correct answer (null is a real answer: "not stated"). The model's own answers are NOT shown,
so they can't bias your labels. Then run `make eval-score`.
"""

import argparse
import json
import random
from pathlib import Path

import psycopg

from ingestion.collector.config import load_settings

OUT = Path(__file__).parent / "labels.jsonl"
LABEL_FIELDS = [
    "role_family",
    "seniority",
    "years_min",
    "degree_min",
    "visa_sponsorship",
    "remote_policy",
    "new_grad_friendly",
    "salary_min",
    "salary_max",
    "required_skills",
]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42, help="same seed -> same sample")
    parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    args = parser.parse_args(argv)

    if OUT.exists() and not args.force:
        print(f"{OUT} already exists (your labels!). Use --force to overwrite.")
        return 1

    with psycopg.connect(load_settings().postgres_dsn) as conn:
        rows = conn.execute(
            """SELECT j.job_key, c.name, j.title, j.url, j.locations, j.compensation_text,
                      j.description_text
               FROM core.jobs j JOIN core.companies c ON c.id = j.company_id
               WHERE j.enriched_at IS NOT NULL
               ORDER BY j.job_key""",
        ).fetchall()
    random.Random(args.seed).shuffle(rows)  # sorted then seeded shuffle -> reproducible sample
    rows = rows[: args.n]

    with OUT.open("w") as f:
        for key, company, title, url, locations, comp, text in rows:
            f.write(
                json.dumps(
                    {
                        "job_key": key,
                        "company": company,
                        "title": title,
                        "url": url,
                        "locations": locations,
                        "compensation_from_board": comp,
                        "label": dict.fromkeys(LABEL_FIELDS, "?"),
                        "description_text": text,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(f"wrote {len(rows)} jobs to {OUT}. Label them, then run `make eval-score`.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
