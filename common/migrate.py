"""Apply every SQL file in infra/postgres, in order:  python -m common.migrate

Same job as `make migrate`, but it needs only Python and a database connection, so it also
runs inside the Docker image (on AWS it is a one-off ECS task). Every statement in those
files is idempotent (IF NOT EXISTS), so running it again is always safe.
"""

import sys
from pathlib import Path

import psycopg

from ingestion.collector.config import load_settings

SQL_DIR = Path(__file__).resolve().parent.parent / "infra" / "postgres"


def sql_files() -> list[Path]:
    return [SQL_DIR / "init.sql", *sorted((SQL_DIR / "migrations").glob("*.sql"))]


def main() -> int:
    with psycopg.connect(load_settings().postgres_dsn, autocommit=True) as conn:
        for path in sql_files():
            print(f"applying {path.relative_to(SQL_DIR.parent.parent)}")
            conn.execute(path.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
