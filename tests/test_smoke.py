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
