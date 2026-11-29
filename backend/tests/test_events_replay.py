from datetime import timedelta

from app.events import append_event
from app.handlers import make_notifier
from app.models import Cycle, EmailLog, Event
from app.replay import run_replay
from app.utils import utcnow

STAFF = {"X-Staff-Key": "test-staff-key"}


def _apply_and_submit(client, cycle_id, email="asha@example.org"):
    created = client.post("/applications", json={"cycle_id": cycle_id, "name": "Asha K", "email": email,
                                                 "data": {"program": "B.Sc CS"}}).json()
    client.post(f"/applications/{created['id']}/submit", headers={"X-Edit-Token": created["edit_token"]})
    return created


def test_event_is_saved_with_the_change(client, open_cycle, db):
    app = _apply_and_submit(client, open_cycle["id"])
    types = [e.event_type for e in db.query(Event).filter(Event.aggregate_id == str(app["id"])).order_by(Event.id)
             if e.aggregate_type == "application"]
    assert types == ["application.drafted", "application.submitted"]


def test_event_rolls_back_with_the_change(db):
    now = utcnow()
    try:
        cycle = Cycle(year=2030, name="x", opens_at=now, closes_at=now + timedelta(days=1))
        db.add(cycle)
        db.flush()
        append_event(db, "cycle.created", "cycle", cycle.id, {})
        raise RuntimeError("something failed before the commit")
    except RuntimeError:
        db.rollback()
    assert db.query(Event).count() == 0
    assert db.query(Cycle).count() == 0


def test_event_commits_with_the_change(db):
    now = utcnow()
    cycle = Cycle(year=2031, name="x", opens_at=now, closes_at=now + timedelta(days=1))
    db.add(cycle)
    db.flush()
    append_event(db, "cycle.created", "cycle", cycle.id, {})
    db.commit()
    assert db.query(Event).count() == 1
    assert db.query(Cycle).count() == 1


def test_same_event_id_is_stored_once(db):
    first = append_event(db, "x.happened", "x", 1, {}, event_id="fixed-id")
    second = append_event(db, "x.happened", "x", 1, {}, event_id="fixed-id")
    db.commit()
    assert first.id == second.id
    assert db.query(Event).count() == 1


def test_replay_from_start_sends_no_duplicate_emails(client, open_cycle, db):
    _apply_and_submit(client, open_cycle["id"])
    sent = []
    handler = make_notifier(lambda to, subject, body: sent.append((to, subject)))

    run_replay(db, "notifier", handler)                          # normal run from the bookmark
    assert len(sent) == 1
    run_replay(db, "notifier", handler)                          # nothing new, nothing sent
    again = run_replay(db, "notifier", handler, mode="start")    # replay everything, twice
    again = run_replay(db, "notifier", handler, mode="start")

    assert len(sent) == 1
    assert db.query(EmailLog).count() == 1
    assert again["duplicates_suppressed"] == 1 and again["side_effects"] == 0


def test_replay_from_a_given_time(client, open_cycle, db):
    _apply_and_submit(client, open_cycle["id"])
    sent = []
    handler = make_notifier(lambda to, subject, body: sent.append(to))
    result = run_replay(db, "notifier", handler, mode="time", from_time=utcnow() - timedelta(hours=1))
    assert result["events_seen"] >= 2 and len(sent) == 1
    none = run_replay(db, "notifier", handler, mode="time", from_time=utcnow() + timedelta(hours=1))
    assert none["events_seen"] == 0


def test_event_committed_late_is_not_missed(db):
    now = utcnow()

    def raw_event(event_id, email):
        db.add(Event(id=event_id, event_id=f"e{event_id}", aggregate_type="application",
                     aggregate_id=str(event_id), event_type="application.submitted",
                     payload={"email": email, "name": "X"}, occurred_at=now, created_at=now))
        db.commit()

    sent = []
    handler = make_notifier(lambda to, subject, body: sent.append(to))
    raw_event(1, "a@example.org")
    raw_event(3, "c@example.org")
    run_replay(db, "notifier", handler, settle_seconds=60)
    assert sent == ["a@example.org", "c@example.org"]

    raw_event(2, "b@example.org")       # id 2 commits AFTER id 3 was already handled
    second = run_replay(db, "notifier", handler, settle_seconds=60)
    assert sent == ["a@example.org", "c@example.org", "b@example.org"]
    assert second["skipped"] == 2       # 1 and 3 were not handled again


def test_bookmark_moves_only_over_settled_events(db):
    old = utcnow() - timedelta(minutes=10)
    now = utcnow()
    db.add(Event(id=1, event_id="e1", aggregate_type="x", aggregate_id="1", event_type="x.y",
                 payload={}, occurred_at=old, created_at=old))
    db.add(Event(id=2, event_id="e2", aggregate_type="x", aggregate_id="2", event_type="x.y",
                 payload={}, occurred_at=now, created_at=now))
    db.commit()
    result = run_replay(db, "notifier", make_notifier(lambda *a: None), settle_seconds=60)
    assert result["bookmark"] == 1


def test_events_and_replay_need_the_staff_key(client):
    assert client.get("/events").status_code == 401
    assert client.post("/replay", json={}).status_code == 401
    assert client.get("/events", headers=STAFF).status_code == 200
    r = client.post("/replay", headers=STAFF, json={"mode": "start"})
    assert r.status_code == 200 and r.json()["events_seen"] == 0
