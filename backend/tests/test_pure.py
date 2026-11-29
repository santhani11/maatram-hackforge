"""Tests for the pure rules (no database, no web server)."""
from datetime import datetime

from app.normalize import normalize_company
from app.profile import EventView, build_profile


def test_company_spellings_collapse_to_one_key():
    names = ["Acme Pvt. Ltd.", "ACME Private Limited", "acme", "Acme Inc.", "The Acme Company"]
    assert {normalize_company(n) for n in names} == {"acme"}


def test_normalisation_rules_are_predictable():
    assert normalize_company("Johnson & Johnson Ltd") == "johnson and johnson"
    assert normalize_company("  Café   Coffee Day  Pvt Ltd ") == "cafe coffee day"
    assert normalize_company("Tata Consultancy Services Limited") == "tata consultancy services"
    assert normalize_company("TCS") == "tcs"            # different spelling: needs an alias
    assert normalize_company("Co") == "co"               # never strips a name down to nothing
    assert normalize_company("") == ""


def _ev(id_, kind, when, **payload):
    return EventView(id=id_, event_type=kind, payload=payload, occurred_at=when)


def test_profile_current_role_and_history():
    events = [
        _ev(1, "career.added", datetime(2023, 1, 1), entry_id="a", company_id=1, company_name="Old Co",
            title="Intern", start_date="2023-01-01", end_date="2023-06-30", source="self_reported"),
        _ev(2, "career.added", datetime(2024, 1, 1), entry_id="b", company_id=2, company_name="New Co",
            title="Engineer", start_date="2024-01-01", end_date=None, source="placement"),
    ]
    profile = build_profile(events)
    assert profile["current"]["entry_id"] == "b"
    assert [e["entry_id"] for e in profile["history"]] == ["b", "a"]
    assert profile["history"][0]["source"] == "placement"


def test_out_of_order_events_give_the_same_answer():
    added = _ev(5, "career.added", datetime(2023, 1, 1), entry_id="x", company_id=1, company_name="Acme",
                title="Engineer", start_date="2023-01-01", end_date=None, source="referral")
    ended = _ev(2, "career.updated", datetime(2024, 6, 1), entry_id="x", end_date="2024-06-01")
    in_order = build_profile([added, ended])
    arrived_backwards = build_profile([ended, added])      # the 'end' event has the lower id
    assert in_order == arrived_backwards
    assert in_order["current"] is None
    assert in_order["history"][0]["end_date"] == "2024-06-01"


def test_duplicates_and_orphan_updates_are_ignored():
    added = _ev(1, "career.added", datetime(2023, 1, 1), entry_id="x", company_id=1, company_name="Acme",
                title="Engineer", start_date="2023-01-01", end_date=None, source="referral")
    duplicate = _ev(2, "career.added", datetime(2023, 1, 2), entry_id="x", company_id=1, company_name="Acme",
                    title="Engineer", start_date="2023-01-01", end_date=None, source="referral")
    orphan = _ev(3, "career.updated", datetime(2023, 2, 1), entry_id="never-added", title="Ghost")
    profile = build_profile([added, duplicate, orphan])
    assert len(profile["history"]) == 1
    assert profile["ignored_events"] == 2


def test_removed_entries_leave_the_profile():
    added = _ev(1, "career.added", datetime(2023, 1, 1), entry_id="x", company_id=1, company_name="Acme",
                title="Engineer", start_date="2023-01-01", end_date=None, source="referral")
    removed = _ev(2, "career.removed", datetime(2023, 3, 1), entry_id="x")
    assert build_profile([added, removed])["history"] == []
