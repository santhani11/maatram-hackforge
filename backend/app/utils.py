from datetime import datetime, timezone


def utcnow():
    """Naive UTC 'now'. All timestamps in the database are naive UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(value):
    """Convert any datetime (aware or naive) to naive UTC."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value
