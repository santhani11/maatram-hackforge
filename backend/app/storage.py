"""S3-compatible object storage. MinIO locally; any S3 provider only needs different settings."""
from .config import get_settings


class S3Storage:
    def __init__(self):
        self.settings = get_settings()
        self._internal = None
        self._public = None
        self._bucket_ready = False

    def _make_client(self, endpoint):
        import boto3
        from botocore.config import Config
        s = self.settings
        return boto3.client(
            "s3", endpoint_url=endpoint or None,
            aws_access_key_id=s.s3_access_key, aws_secret_access_key=s.s3_secret_key,
            region_name=s.s3_region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))

    @property
    def internal(self):
        """Used by the server to talk to storage (inside Docker: http://minio:9000)."""
        if self._internal is None:
            self._internal = self._make_client(self.settings.s3_endpoint_url)
        return self._internal

    @property
    def public(self):
        """Only used to sign links for the browser (e.g. http://localhost:9000)."""
        if self._public is None:
            self._public = self._make_client(
                self.settings.s3_public_endpoint_url or self.settings.s3_endpoint_url)
        return self._public

    def ensure_bucket(self):
        from botocore.exceptions import ClientError
        try:
            self.internal.head_bucket(Bucket=self.settings.s3_bucket)
        except ClientError:
            self.internal.create_bucket(Bucket=self.settings.s3_bucket)

    def presign_post(self, key, content_type, max_bytes):
        """A short-lived signed form. The storage service itself enforces the content type
        and the size range, so an oversized file is refused even if the browser tries."""
        if not self._bucket_ready:   # storage may have started after the API: try again now
            try:
                self.ensure_bucket()
                self._bucket_ready = True
            except Exception:
                pass   # the browser upload will then fail with a clear storage error
        return self.public.generate_presigned_post(
            Bucket=self.settings.s3_bucket, Key=key,
            Fields={"Content-Type": content_type},
            Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, max_bytes]],
            ExpiresIn=self.settings.presign_expiry)

    def presign_put(self, key, content_type, size_bytes):
        """For providers without browser POST forms (Cloudflare R2, Backblaze B2). The signed link
        is for exactly this content type and size; the server checks the object again afterwards."""
        url = self.public.generate_presigned_url(
            "put_object", ExpiresIn=self.settings.presign_expiry,
            Params={"Bucket": self.settings.s3_bucket, "Key": key,
                    "ContentType": content_type, "ContentLength": size_bytes})
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}, "fields": {}}

    def head(self, key):
        from botocore.exceptions import ClientError
        try:
            r = self.internal.head_object(Bucket=self.settings.s3_bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return {"size": r["ContentLength"], "content_type": r.get("ContentType")}

    def delete(self, key):
        self.internal.delete_object(Bucket=self.settings.s3_bucket, Key=key)


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        _storage = S3Storage()
    return _storage
