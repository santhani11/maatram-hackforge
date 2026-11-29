from tests.test_admission import apply, submit


def sign(client, app, size=1000):
    return client.post("/uploads/sign", headers={"X-Edit-Token": app["edit_token"]},
                       json={"owner_type": "application", "owner_id": app["id"], "filename": "a.pdf",
                             "content_type": "application/pdf", "size_bytes": size})


def test_default_mode_is_a_signed_form(client, open_cycle):
    data = sign(client, apply(client, open_cycle["id"])).json()
    assert data["method"] == "POST" and data["fields"]


def test_put_mode_for_r2_and_b2(client, open_cycle, monkeypatch):
    monkeypatch.setenv("S3_UPLOAD_MODE", "put")
    data = sign(client, apply(client, open_cycle["id"])).json()
    assert data["method"] == "PUT" and data["headers"]["Content-Type"] == "application/pdf"


def test_put_mode_still_refuses_oversized_files(client, open_cycle, monkeypatch):
    monkeypatch.setenv("S3_UPLOAD_MODE", "put")
    assert sign(client, apply(client, open_cycle["id"]), size=50_000_000).status_code == 413
