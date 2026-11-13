"""Settings, read once from environment variables (.env locally, Secrets Manager on AWS later)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    postgres_dsn: str
    kafka_bootstrap: str
    s3_endpoint: str | None
    s3_access_key: str
    s3_secret_key: str
    s3_bucket_raw: str
    topic_raw: str = "jobs.raw"
    user_agent: str = "JobRadar/0.1 (personal job-search project)"


def load_settings() -> Settings:
    e = os.environ
    return Settings(
        postgres_dsn=(
            f"host={e['POSTGRES_HOST']} port={e['POSTGRES_PORT']} dbname={e['POSTGRES_DB']} "
            f"user={e['POSTGRES_USER']} password={e['POSTGRES_PASSWORD']}"
        ),
        kafka_bootstrap=e["KAFKA_BOOTSTRAP_SERVERS"],
        s3_endpoint=e.get("S3_ENDPOINT_URL") or None,  # unset on real AWS
        s3_access_key=e["S3_ACCESS_KEY"],
        s3_secret_key=e["S3_SECRET_KEY"],
        s3_bucket_raw=e["S3_BUCKET_RAW"],
    )
