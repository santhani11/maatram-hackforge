from app.models import Upload

STAFF = {"X-Staff-Key": "test-staff-key"}   # MAX_UPLOAD_BYTES is 1000 in the tests


def make_application(client, cycle_id):
    return client.post("/applications", json={"cycle_id": cycle_id, "name": "Asha K", "email": "asha@example.org",
                                              "data": {}}).json()


def sign(client, app, **overrides):
    body = {"owner_type": "application", "owner_id": app["id"], "filename": "id proof.pdf",
            "content_type": "application/pdf", "size_bytes": 500}
    body.update(overrides)
    return client.post("/uploads/sign", json=body, headers={"X-Edit-Token": app["edit_token"]})


def test_signing_a_valid_upload(client, open_cycle):
    app = make_application(client, open_cycle["id"])
    response = sign(client, app)
    assert response.status_code == 200
    data = response.json()
    assert data["url"].startswith("http") and data["fields"]["key"] == data["object_key"]
    assert " " not in data["object_key"]                  # file names are cleaned


def test_oversized_file_is_refused_before_signing(client, open_cycle):
    app = make_application(client, open_cycle["id"])
    response = sign(client, app, size_bytes=5000)
    assert response.status_code == 413


def test_wrong_file_type_is_refused(client, open_cycle):
    app = make_application(client, open_cycle["id"])
    assert sign(client, app, content_type="text/html").status_code == 415
    assert sign(client, app, size_bytes=0).status_code == 422


def test_someone_elses_application_cannot_be_used(client, open_cycle):
    app = make_application(client, open_cycle["id"])
    response = client.post("/uploads/sign", headers={"X-Edit-Token": "wrong"}, json={
        "owner_type": "application", "owner_id": app["id"], "filename": "a.pdf",
        "content_type": "application/pdf", "size_bytes": 10})
    assert response.status_code == 403


def test_confirming_a_real_upload(client, open_cycle, storage, db):
    app = make_application(client, open_cycle["id"])
    data = sign(client, app).json()
    storage.objects[data["object_key"]] = {"size": 500, "content_type": "application/pdf"}
    response = client.post(f"/uploads/{data['upload_id']}/confirm", headers={"X-Edit-Token": app["edit_token"]})
    assert response.status_code == 200 and response.json()["status"] == "confirmed"
    assert db.get(Upload, data["upload_id"]).status == "confirmed"


def test_oversized_upload_that_reaches_storage_is_rejected_and_removed(client, open_cycle, storage, db):
    app = make_application(client, open_cycle["id"])
    data = sign(client, app).json()
    storage.objects[data["object_key"]] = {"size": 5000, "content_type": "application/pdf"}   # bypassed the browser check
    response = client.post(f"/uploads/{data['upload_id']}/confirm", headers={"X-Edit-Token": app["edit_token"]})
    assert response.status_code == 413
    assert data["object_key"] not in storage.objects
    assert db.get(Upload, data["upload_id"]).status == "rejected"


def test_confirming_before_the_file_arrives(client, open_cycle):
    app = make_application(client, open_cycle["id"])
    data = sign(client, app).json()
    response = client.post(f"/uploads/{data['upload_id']}/confirm", headers={"X-Edit-Token": app["edit_token"]})
    assert response.status_code == 409
