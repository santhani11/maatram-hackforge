"""Builds an alumnus's current profile by replaying their career events.

Pure functions (no database), so the tricky ordering rules are easy to test.
Events are applied in the order they HAPPENED (occurred_at, then id), not the order they
arrived, so late or out-of-order events still give the right answer. Duplicate 'added'
events for the same entry are ignored; updates for unknown entries are ignored and counted.
"""
from dataclasses import dataclass


@dataclass
class EventView:
    id: int
    event_type: str
    payload: dict
    occurred_at: object


def build_profile(events):
    ordered = sorted(events, key=lambda e: (e.occurred_at, e.id))
    entries = {}
    ignored = 0
    for ev in ordered:
        p = ev.payload or {}
        entry_id = p.get("entry_id")
        if ev.event_type == "career.added":
            if entry_id in entries:
                ignored += 1
                continue
            entries[entry_id] = {
                "entry_id": entry_id,
                "company_id": p.get("company_id"),
                "company_name": p.get("company_name"),
                "title": p.get("title"),
                "start_date": p.get("start_date"),
                "end_date": p.get("end_date"),
                "source": p.get("source"),
                "removed": False,
            }
        elif ev.event_type == "career.updated":
            entry = entries.get(entry_id)
            if entry is None:
                ignored += 1
                continue
            for key in ("title", "start_date", "end_date", "company_id", "company_name"):
                if key in p:
                    entry[key] = p[key]
        elif ev.event_type == "career.removed":
            entry = entries.get(entry_id)
            if entry is None:
                ignored += 1
                continue
            entry["removed"] = True
    history = sorted(
        (e for e in entries.values() if not e["removed"]),
        key=lambda e: (e["start_date"] or "", e["entry_id"] or ""),
        reverse=True,
    )
    current_all = [e for e in history if not e["end_date"]]
    return {
        "current": current_all[0] if current_all else None,
        "current_all": current_all,
        "history": history,
        "ignored_events": ignored,
    }
