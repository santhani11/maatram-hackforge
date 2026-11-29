from datetime import timedelta

from app.models import Cycle
from app.utils import utcnow

STAFF = {"X-Staff-Key": "test-staff-key"}


def apply(client, cycle_id, email="asha@example.org", program="B.Sc CS"):
    response = client.post("/applications", json={"cycle_id": cycle_id, "name": "Asha K", "email": email,
                                                  "data": {"program": program}})
    assert response.status_code == 201, response.text
    return response.json()


def submit(client, app):
    response = client.post(f"/applications/{app['id']}/submit", headers={"X-Edit-Token": app["edit_token"]})
    assert response.status_code == 200, response.text
    return response.json()


def decide(client, ids, decision, reason=None):
    return client.post("/applications/bulk-decision", headers=STAFF,
                       json={"application_ids": ids, "decision": decision, "reason": reason})


def test_apply_shortlist_select_creates_a_linked_student(client, open_cycle):
    app = submit(client, apply(client, open_cycle["id"]))
    assert decide(client, [app["id"]], "shortlist").json()["ok"] == 1
    assert decide(client, [app["id"]], "select").json()["ok"] == 1
    students = client.get("/students", headers=STAFF).json()
    assert len(students) == 1
    assert students[0]["application_id"] == app["id"]
    assert students[0]["email"] == "asha@example.org"


def test_every_status_change_is_in_the_audit_trail(client, open_cycle):
    app = apply(client, open_cycle["id"])
    submit(client, app)
    decide(client, [app["id"]], "shortlist")
    decide(client, [app["id"]], "select", "Great interview")
    history = client.get(f"/applications/{app['id']}/history", headers=STAFF).json()
    assert [(h["from"], h["to"]) for h in history] == [
        (None, "draft"), ("draft", "submitted"), ("submitted", "shortlisted"), ("shortlisted", "selected")]
    assert history[-1]["reason"] == "Great interview"


def test_rejecting_needs_a_reason(client, open_cycle):
    app = submit(client, apply(client, open_cycle["id"]))
    response = decide(client, [app["id"]], "reject")
    assert response.status_code == 422
    assert decide(client, [app["id"]], "reject", "Incomplete documents").json()["ok"] == 1


def test_bulk_decision_reports_each_application(client, open_cycle):
    ready = submit(client, apply(client, open_cycle["id"], "one@example.org"))
    draft = apply(client, open_cycle["id"], "two@example.org")        # never submitted
    result = decide(client, [ready["id"], draft["id"], 9999], "shortlist").json()
    assert [r["ok"] for r in result["results"]] == [True, False, False]
    assert result["ok"] == 1 and result["failed"] == 2


def test_cannot_decide_twice(client, open_cycle):
    app = submit(client, apply(client, open_cycle["id"]))
    decide(client, [app["id"]], "reject", "Not eligible")
    again = decide(client, [app["id"]], "select").json()
    assert again["ok"] == 0


def test_submission_after_the_cycle_closes_is_refused(client, open_cycle, db):
    app = apply(client, open_cycle["id"])
    cycle = db.get(Cycle, open_cycle["id"])
    cycle.closes_at = utcnow() - timedelta(hours=1)
    db.commit()
    response = client.post(f"/applications/{app['id']}/submit", headers={"X-Edit-Token": app["edit_token"]})
    assert response.status_code == 409
    edit = client.put(f"/applications/{app['id']}", headers={"X-Edit-Token": app["edit_token"]},
                      json={"name": "New name"})
    assert edit.status_code == 409


def test_drafts_can_be_saved_and_resumed(client, open_cycle):
    app = apply(client, open_cycle["id"], program="")
    token = {"X-Edit-Token": app["edit_token"]}
    incomplete = client.post(f"/applications/{app['id']}/submit", headers=token)
    assert incomplete.status_code == 422 and "program" in incomplete.json()["detail"]
    client.put(f"/applications/{app['id']}", headers=token, json={"data": {"program": "B.Com"}})
    resumed = client.get(f"/applications/{app['id']}", headers=token).json()
    assert resumed["data"]["program"] == "B.Com" and resumed["status"] == "draft"
    assert submit(client, app)["status"] == "submitted"


def test_applicants_need_their_own_token(client, open_cycle):
    app = apply(client, open_cycle["id"])
    assert client.get(f"/applications/{app['id']}").status_code == 403
    assert client.put(f"/applications/{app['id']}", headers={"X-Edit-Token": "wrong"}, json={}).status_code == 403


def test_one_application_per_email_per_cycle(client, open_cycle):
    apply(client, open_cycle["id"])
    again = client.post("/applications", json={"cycle_id": open_cycle["id"], "name": "A", "email": "asha@example.org",
                                               "data": {}})
    assert again.status_code == 409


def test_cycles_are_separate_and_can_be_compared(client, open_cycle):
    now = utcnow()
    earlier = client.post("/cycles", headers=STAFF, json={
        "year": 2025, "opens_at": (now - timedelta(days=2)).isoformat(),
        "closes_at": (now + timedelta(days=5)).isoformat()}).json()
    a = submit(client, apply(client, earlier["id"], "a@example.org"))
    b = submit(client, apply(client, earlier["id"], "b@example.org"))
    c = submit(client, apply(client, open_cycle["id"], "c@example.org"))
    decide(client, [a["id"]], "select")
    decide(client, [b["id"]], "reject", "No")

    only_2025 = client.get(f"/applications?cycle_id={earlier['id']}", headers=STAFF).json()
    assert {x["email"] for x in only_2025} == {"a@example.org", "b@example.org"}
    only_selected = client.get(f"/applications?cycle_id={earlier['id']}&status=selected", headers=STAFF).json()
    assert [x["email"] for x in only_selected] == ["a@example.org"]

    report = client.get("/cycles/compare?year_a=2025&year_b=2026", headers=STAFF).json()
    assert report["a"]["submitted_total"] == 2 and report["a"]["selected"] == 1
    assert report["a"]["selection_rate"] == 0.5
    assert report["b"]["submitted_total"] == 1 and report["b"]["selected"] == 0
    assert report["delta"]["submitted_total"] == -1


def test_staff_endpoints_need_the_key(client, open_cycle):
    assert client.get("/applications").status_code == 401
    assert client.get("/applications", headers={"X-Staff-Key": "wrong"}).status_code == 401
    assert client.post("/applications/bulk-decision", json={"application_ids": [1], "decision": "select"}).status_code == 401
    assert client.get("/cycles").status_code == 200        # the list of intakes is public
