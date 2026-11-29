"""All settings come from environment variables. Nothing secret lives in the code."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    staff_api_key: str
    max_upload_bytes: int
    allowed_content_types: tuple
    s3_endpoint_url: str
    s3_public_endpoint_url: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    s3_region: str
    presign_expiry: int
    settle_seconds: int
    worker_poll_seconds: int
    s3_upload_mode: str
    run_worker_in_api: bool
    db_ssl: bool


def get_settings() -> Settings:
    e = os.environ
    types = e.get("ALLOWED_CONTENT_TYPES", "application/pdf,image/png,image/jpeg")
    return Settings(
        database_url=e.get("DATABASE_URL", "sqlite:///./hackforge.db"),
        staff_api_key=e.get("STAFF_API_KEY", ""),
        max_upload_bytes=int(e.get("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))),
        allowed_content_types=tuple(t.strip() for t in types.split(",") if t.strip()),
        s3_endpoint_url=e.get("S3_ENDPOINT_URL", ""),
        s3_public_endpoint_url=e.get("S3_PUBLIC_ENDPOINT_URL", ""),
        s3_access_key=e.get("S3_ACCESS_KEY", ""),
        s3_secret_key=e.get("S3_SECRET_KEY", ""),
        s3_bucket=e.get("S3_BUCKET", "uploads"),
        s3_region=e.get("S3_REGION", "us-east-1"),
        presign_expiry=int(e.get("PRESIGN_EXPIRY_SECONDS", "300")),
        settle_seconds=int(e.get("REPLAY_SETTLE_SECONDS", "60")),
        worker_poll_seconds=int(e.get("WORKER_POLL_SECONDS", "5")),
        s3_upload_mode=e.get("S3_UPLOAD_MODE", "post").lower(),          # post (MinIO, AWS) or put (R2, B2)
        run_worker_in_api=e.get("RUN_WORKER_IN_API", "").lower() in ("1", "true", "yes"),
        db_ssl=e.get("DB_SSL", "").lower() in ("1", "true", "yes"),      # needed by cloud MySQL such as Aiven
    )
