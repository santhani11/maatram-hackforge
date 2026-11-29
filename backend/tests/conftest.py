import os

# Tests run on an in-memory SQLite database and a fake object store: no Docker needed.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["STAFF_API_KEY"] = "test-staff-key"
os.environ["MAX_UPLOAD_BYTES"] = "1000"

from datetime import timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, get_engine, new_session  # noqa: E402
from app import models  # noqa: E402,F401
from app.main import app as fastapi_app  # noqa: E402
from app.storage import get_storage  # noqa: E402
from app.utils import utcnow  # noqa: E402

STAFF = {"X-Staff-Key": "test-staff-key"}


class FakeStorage:
    """Stands in for MinIO/S3. Tests put 'uploaded' files into .objects."""

    def __init__(self):
        self.objects = {}

    def presign_post(self, key, content_type, max_bytes):
        return {"url": "http://fake-storage/upload",
                "fields": {"key": key, "Content-Type": content_type}}

    def presign_put(self, key, content_type, size_bytes):
        return {"url": "http://fake-storage/" + key, "method": "PUT",
                "headers": {"Content-Type": content_type}, "fields": {}}

    def head(self, key):
        return self.objects.get(key)

    def delete(self, key):
        self.objects.pop(key, None)

    def ensure_bucket(self):
        pass


@pytest.fixture(autouse=True)
def fresh_db():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db():
    session = new_session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def storage():
    fake = FakeStorage()
    fastapi_app.dependency_overrides[get_storage] = lambda: fake
    yield fake
    fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(storage):
    return TestClient(fastapi_app)


@pytest.fixture
def open_cycle(client):
    now = utcnow()
    response = client.post("/cycles", headers=STAFF, json={
        "year": 2026,
        "opens_at": (now - timedelta(days=1)).isoformat(),
        "closes_at": (now + timedelta(days=30)).isoformat()})
    assert response.status_code == 201, response.text
    return response.json()
