"""Replaying the event log for background workers.

Modes
  bookmark : continue from this worker's last bookmark (normal operation)
  start    : replay everything from the first event
  time     : replay every event created at or after `from_time`

No duplicate side effects (emails):
  * bookmark mode records each handled event in consumer_processed in the SAME transaction
    as the handler's work, so an event is never handled twice.
  * start/time modes re-run handlers on purpose; handlers are idempotent (the email_log has a
    unique key per event and kind), so repeating them sends nothing twice.

No missed events (out-of-order commits):
  Auto-increment ids are handed out when a transaction starts, but become visible when it
  commits, so id 7 can appear after id 8 has already been processed. The bookmark therefore
  only moves over events older than `settle_seconds`; younger ones are re-scanned on the next
  run and skipped if already handled. Assumption: a transaction commits within that window.
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import get_settings
from .models import ConsumerProcessed, ConsumerProgress, Event
from .utils import utcnow

PAGE_SIZE = 500


def _iter_events(db, after_id=0, since=None):
    last_id = after_id
    while True:
        query = select(Event).where(Event.id > last_id).order_by(Event.id).limit(PAGE_SIZE)
        if since is not None:
            query = query.where(Event.created_at >= since)
        page = db.execute(query).scalars().all()
        if not page:
            return
        for event in page:
            yield event
        last_id = page[-1].id


def _apply(db, handler, event, result, consumer=None):
    try:
        effect = handler(db, event)
        if consumer:
            db.add(ConsumerProcessed(consumer=consumer, event_id=event.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        effect = False
        if consumer:
            try:
                db.add(ConsumerProcessed(consumer=consumer, event_id=event.id))
                db.commit()
            except IntegrityError:
                db.rollback()
    result["events_seen"] += 1
    if effect is True:
        result["side_effects"] += 1
    elif effect is False:
        result["duplicates_suppressed"] += 1


def run_replay(db, consumer, handler, mode="bookmark", from_time=None, settle_seconds=None):
    result = {"consumer": consumer, "mode": mode, "events_seen": 0, "side_effects": 0,
              "duplicates_suppressed": 0, "skipped": 0}

    if mode in ("start", "time"):
        if mode == "time" and from_time is None:
            raise ValueError("from_time is required when mode is 'time'")
        since = from_time if mode == "time" else None
        for event in _iter_events(db, 0, since):
            _apply(db, handler, event, result)
        return result

    if mode != "bookmark":
        raise ValueError("mode must be bookmark, start or time")

    if settle_seconds is None:
        settle_seconds = get_settings().settle_seconds
    progress = db.get(ConsumerProgress, consumer)
    if progress is None:
        progress = ConsumerProgress(consumer=consumer, bookmark=0, updated_at=utcnow())
        db.add(progress)
        db.commit()
    start = progress.bookmark
    done = {
        row[0] for row in db.execute(
            select(ConsumerProcessed.event_id).where(
                ConsumerProcessed.consumer == consumer, ConsumerProcessed.event_id > start))
    }
    cutoff = utcnow() - timedelta(seconds=settle_seconds)
    new_bookmark = start
    advancing = True
    for event in _iter_events(db, start):
        if event.id in done:
            result["skipped"] += 1
        else:
            _apply(db, handler, event, result, consumer=consumer)
        if advancing and event.created_at <= cutoff:
            new_bookmark = event.id
        else:
            advancing = False
    if new_bookmark > progress.bookmark:
        progress.bookmark = new_bookmark
        progress.updated_at = utcnow()
        db.commit()
    result["bookmark"] = progress.bookmark
    return result
