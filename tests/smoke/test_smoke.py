"""Phase 0 smoke tests: is every piece of local infrastructure reachable?

Run with `make test` after `make up`.
"""

import os

import boto3
import psycopg
from confluent_kafka.admin import AdminClient
from dotenv import load_dotenv

load_dotenv()

EXPECTED_TOPICS = {"jobs.raw", "jobs.enriched", "jobs.dlq", "applications.events"}


def test_postgres_has_pgvector():
    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    ) as conn:
        exts = {r[0] for r in conn.execute("SELECT extname FROM pg_extension")}
        assert "vector" in exts
        # pgvector actually works: distance between two 3-d vectors
        (dist,) = conn.execute("SELECT '[1,0,0]'::vector <-> '[0,1,0]'::vector").fetchone()
        assert round(dist, 4) == 1.4142


def test_kafka_topics_exist():
    admin = AdminClient({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"]})
    topics = set(admin.list_topics(timeout=10).topics)
    assert EXPECTED_TOPICS <= topics, f"missing: {EXPECTED_TOPICS - topics}"


def test_s3_bucket_exists():
    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
        region_name="us-east-1",
    )
    buckets = {b["Name"] for b in s3.list_buckets()["Buckets"]}
    assert os.environ["S3_BUCKET_RAW"] in buckets


def test_api_answers_from_the_analytics_tables():
    """Needs `make dbt` to have run. Checks every dashboard endpoint against real data."""
    from fastapi.testclient import TestClient

    from api.main import app

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        meta = client.get("/api/meta").json()
        assert len(meta["role_families"]) > 5

        everything = client.get("/api/overview").json()
        narrow = client.get("/api/overview?role_family=data_engineering&us_only=true").json()
        assert 0 < narrow["open_jobs"] < everything["open_jobs"]

        skills = client.get(
            "/api/skills?role_family=data_engineering&level=new_grad_friendly&days=90"
        ).json()
        assert skills["jobs_now"] > 0 and len(skills["skills"]) > 0
        assert all(0 < s["share_now"] <= 1 for s in skills["skills"])

        for url in (
            "/api/skills/trend?skill=python",
            "/api/salaries",
            "/api/salaries?role_family=software_engineering",
            "/api/companies",
            "/api/companies?sort=sponsors&role_family=software_engineering",
            "/api/sponsorship",
            "/api/jobs?skill=Kafka&limit=5",
        ):
            body = client.get(url)
            assert body.status_code == 200 and len(body.json()) > 0, url
