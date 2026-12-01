"""Write a labeling file for match quality:  python -m evals.matching.sample

Takes the top 25 matches for the active resume plus 25 picked at random from ranks 26-200,
shuffles them, and writes evals/matching/labels.jsonl with "fit": "?" on every line.
The rank and score are kept in a separate file (ranking.json) so they cannot bias your labels.
You replace each "?" with "good" or "bad", then run `make match-score`.
"""

import json
import random
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector

from agent import matching, profile, resume
from ingestion.collector.config import load_settings

HERE = Path(__file__).parent
TOP, EXTRA, POOL, SEED = 25, 25, 200, 42


def main() -> int:
    with psycopg.connect(load_settings().postgres_dsn) as conn:
        register_vector(conn)
        active = resume.load_active(conn)
        if not active:
            print("Upload a resume first (dashboard -> Profile).")
            return 1
        ranked = matching.find_matches(conn, active, profile.load(conn), POOL)

    rng = random.Random(SEED)
    rest = ranked[TOP:]
    chosen = ranked[:TOP] + rng.sample(rest, min(EXTRA, len(rest)))
    ranking = {m.job["job_key"]: {"rank": ranked.index(m) + 1, "score": m.score} for m in chosen}
    rng.shuffle(chosen)

    with (HERE / "labels.jsonl").open("w") as f:
        for m in chosen:
            j = m.job
            line = {
                "job_key": j["job_key"],
                "title": j["title"],
                "company": j["company_name"],
                "level": j["seniority"],
                "url": j["url"],
                "summary": j["summary"],
                "fit": "?",
            }
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    (HERE / "ranking.json").write_text(json.dumps(ranking, indent=1))
    print(f"wrote {len(chosen)} jobs to {HERE / 'labels.jsonl'}; label each fit as good or bad")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
