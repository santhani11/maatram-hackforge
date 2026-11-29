"""Background worker: replays new events and sends notification emails.

  python -m app.worker                      keep running, continue from the bookmark
  python -m app.worker --once               one pass, then exit
  python -m app.worker --from-start         replay everything from the first event, then exit
  python -m app.worker --from-time 2026-01-01T00:00:00   replay events created since then
"""
import argparse
import logging
import time
from datetime import datetime

from sqlalchemy import inspect

from .config import get_settings
from . import models  # noqa: F401  (registers the tables)
from .db import Base, get_engine, new_session
from .handlers import CONSUMERS
from .replay import run_replay
from .utils import to_naive_utc

log = logging.getLogger("hackforge.worker")


def wait_for_schema():
    engine = get_engine()
    while True:
        try:
            existing = set(inspect(engine).get_table_names())
            if set(Base.metadata.tables) <= existing:   # wait for ALL tables, not just the first one
                return
        except Exception as exc:
            log.warning("Waiting for the database: %s", exc.__class__.__name__)
        time.sleep(2)


def run_once(consumer, mode="bookmark", from_time=None):
    db = new_session()
    try:
        result = run_replay(db, consumer, CONSUMERS[consumer], mode=mode, from_time=from_time)
    finally:
        db.close()
    if result["events_seen"]:
        log.info("%s", result)
    return result


def loop_forever(consumer="notifier"):
    poll = get_settings().worker_poll_seconds
    log.info("Worker started, polling every %ss", poll)
    while True:
        try:
            run_once(consumer)
        except Exception:
            log.exception("Replay pass failed; will retry")
        time.sleep(poll)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--consumer", default="notifier")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--from-start", action="store_true")
    parser.add_argument("--from-time")
    args = parser.parse_args()
    wait_for_schema()
    if args.from_start:
        print(run_once(args.consumer, "start"))
        return
    if args.from_time:
        print(run_once(args.consumer, "time", to_naive_utc(datetime.fromisoformat(args.from_time))))
        return
    if args.once:
        print(run_once(args.consumer))
        return
    loop_forever(args.consumer)


if __name__ == "__main__":
    main()
