"""Write raw board responses to the S3 data lake, exactly as received (gzipped JSON).

Layout (Hive-style partitions, so Athena/Spark can query by date later):
  raw/ats=<ats>/board=<slug>/dt=<YYYY-MM-DD>/<run_id>.json.gz
"""

import gzip
import json
import os

import boto3

from .config import Settings
from .models import Company


class RawStore:
    def __init__(self, settings: Settings):
        self.bucket = settings.s3_bucket_raw
        self.s3 = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=os.getenv("AWS_REGION", "us-east-1"),
        )

    def put_board_snapshot(self, company: Company, run_id: str, run_date: str, payload) -> str:
        key = f"raw/ats={company.ats}/board={company.board_slug}/dt={run_date}/{run_id}.json.gz"
        body = gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        self.s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=body,
            ContentType="application/json",
            ContentEncoding="gzip",
        )
        return f"s3://{self.bucket}/{key}"
