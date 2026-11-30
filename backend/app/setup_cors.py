"""One-time helper: lets browsers upload straight to the storage bucket (CORS rule).

Run once per bucket, for example:  python -m app.setup_cors
It reads the same S3_* settings as the app. Set CORS_ORIGINS (comma separated) to limit the
allowed websites; the default "*" allows any website.
"""
import os
import sys

import boto3
from botocore.config import Config

from .config import get_settings


def main() -> int:
    s = get_settings()
    origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
    client = boto3.client(
        "s3", endpoint_url=s.s3_endpoint_url, aws_access_key_id=s.s3_access_key,
        aws_secret_access_key=s.s3_secret_key, region_name=s.s3_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=10, retries={"max_attempts": 2}))
    rules = {"CORSRules": [{
        "AllowedOrigins": origins,
        "AllowedMethods": ["PUT", "POST", "GET", "HEAD"],
        "AllowedHeaders": ["*"],
        "ExposeHeaders": ["ETag"],
        "MaxAgeSeconds": 3600,
    }]}
    try:
        client.put_bucket_cors(Bucket=s.s3_bucket, CORSConfiguration=rules)
    except Exception as exc:  # show the reason, never the keys
        print("Could not set the CORS rule:", type(exc).__name__, str(exc)[:300])
        return 1
    print("CORS rule saved for bucket", s.s3_bucket, "- allowed origins:", ", ".join(origins))
    return 0


if __name__ == "__main__":
    sys.exit(main())
