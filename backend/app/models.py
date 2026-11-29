import json

from sqlalchemy import (BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint)
from sqlalchemy.types import TypeDecorator

from .db import Base
from .utils import utcnow

# BIGINT in MariaDB, plain INTEGER in SQLite (needed for auto-increment there).
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class JSONText(TypeDecorator):
    """JSON stored as text, so it behaves the same on MariaDB and SQLite."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else json.dumps(value, default=str)

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(value)


# ---------- event log ----------

class Event(Base):
    """Append-only. Rows are inserted in the same transaction as the change they describe
    and are never updated or deleted."""
    __tablename__ = "events"
    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    event_id = Column(String(36), nullable=False, unique=True)
    aggregate_type = Column(String(40), nullable=False)
    aggregate_id = Column(String(64), nullable=False)
    event_type = Column(String(60), nullable=False)
    payload = Column(JSONText, nullable=False, default=dict)
    occurred_at = Column(DateTime, nullable=False, default=utcnow)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_events_aggregate", "aggregate_type", "aggregate_id"),
        Index("ix_events_created", "created_at"),
    )


class ConsumerProgress(Base):
    """The bookmark of each background worker."""
    __tablename__ = "consumer_progress"
    consumer = Column(String(60), primary_key=True)
    bookmark = Column(BigInteger, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=utcnow)


class ConsumerProcessed(Base):
    """Which events a worker has already handled. Lets it skip duplicates and still pick up
    events that were committed out of order (lower id, committed later)."""
    __tablename__ = "consumer_processed"
    id = Column(Integer, primary_key=True, autoincrement=True)
    consumer = Column(String(60), nullable=False)
    event_id = Column(BigInteger, nullable=False)
    __table_args__ = (UniqueConstraint("consumer", "event_id", name="uq_consumer_event"),)


class EmailLog(Base):
    """One row per email actually sent. The unique key is what prevents duplicates,
    even when events are replayed from the start."""
    __tablename__ = "email_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(36), nullable=False)
    kind = Column(String(40), nullable=False)
    to_email = Column(String(255), nullable=False)
    subject = Column(String(255), nullable=False)
    sent_at = Column(DateTime, nullable=False, default=utcnow)
    __table_args__ = (UniqueConstraint("event_id", "kind", name="uq_email_event_kind"),)


# ---------- admission ----------

class Cycle(Base):
    __tablename__ = "cycles"
    id = Column(Integer, primary_key=True, autoincrement=True)
    year = Column(Integer, nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    opens_at = Column(DateTime, nullable=False)
    closes_at = Column(DateTime, nullable=False)


class Application(Base):
    __tablename__ = "applications"
    id = Column(Integer, primary_key=True, autoincrement=True)
    cycle_id = Column(Integer, ForeignKey("cycles.id"), nullable=False)
    email = Column(String(255), nullable=False)
    name = Column(String(200), nullable=False)
    data = Column(JSONText, nullable=False, default=dict)
    status = Column(String(20), nullable=False, default="draft")
    decision_reason = Column(Text, nullable=True)
    edit_token = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow)
    submitted_at = Column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint("cycle_id", "email", name="uq_application_cycle_email"),
        Index("ix_application_status", "cycle_id", "status"),
    )


class StatusHistory(Base):
    """Audit trail: every status change, who made it and why."""
    __tablename__ = "status_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, index=True)
    from_status = Column(String(20), nullable=True)
    to_status = Column(String(20), nullable=False)
    reason = Column(Text, nullable=True)
    actor = Column(String(60), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, unique=True)
    cycle_id = Column(Integer, ForeignKey("cycles.id"), nullable=False)
    name = Column(String(200), nullable=False)
    email = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


# ---------- alumni ----------

class Alumnus(Base):
    __tablename__ = "alumni"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    email = Column(String(255), nullable=True, unique=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Company(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True, autoincrement=True)
    canonical_name = Column(String(200), nullable=False)
    normalized_key = Column(String(200), nullable=False, unique=True)
    merged_into_id = Column(Integer, ForeignKey("companies.id"), nullable=True)


class CompanyAlias(Base):
    __tablename__ = "company_aliases"
    id = Column(Integer, primary_key=True, autoincrement=True)
    alias_key = Column(String(200), nullable=False, unique=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)


# ---------- uploads ----------

class Upload(Base):
    __tablename__ = "uploads"
    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_type = Column(String(20), nullable=False)
    owner_id = Column(Integer, nullable=False)
    object_key = Column(String(400), nullable=False, unique=True)
    filename = Column(String(200), nullable=False)
    content_type = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime, nullable=False, default=utcnow)
    confirmed_at = Column(DateTime, nullable=True)
