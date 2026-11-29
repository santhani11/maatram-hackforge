from datetime import date, datetime
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from .utils import to_naive_utc

Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=255,
                                         pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class CycleIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    name: Optional[str] = None
    opens_at: datetime
    closes_at: datetime

    @field_validator("opens_at", "closes_at")
    @classmethod
    def _naive(cls, v):
        return to_naive_utc(v)


class ApplicationIn(BaseModel):
    cycle_id: int
    name: Name
    email: Email
    data: Dict[str, Any] = Field(default_factory=dict)


class ApplicationUpdate(BaseModel):
    name: Optional[Name] = None
    data: Optional[Dict[str, Any]] = None


class BulkDecisionIn(BaseModel):
    application_ids: List[int] = Field(min_length=1, max_length=500)
    decision: Literal["shortlist", "select", "reject"]
    reason: Optional[str] = None

    @model_validator(mode="after")
    def _reason_for_reject(self):
        if self.decision == "reject" and not (self.reason and len(self.reason.strip()) >= 3):
            raise ValueError("A reason (at least 3 characters) is required to reject applications")
        return self


class AlumnusIn(BaseModel):
    name: Name
    email: Optional[Email] = None
    student_id: Optional[int] = None


class CareerIn(BaseModel):
    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    start_date: date
    end_date: Optional[date] = None
    source: Literal["self_reported", "referral", "placement"]
    occurred_at: Optional[datetime] = None

    @field_validator("occurred_at")
    @classmethod
    def _naive(cls, v):
        return to_naive_utc(v)


class CareerPatch(BaseModel):
    title: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    occurred_at: Optional[datetime] = None

    @field_validator("occurred_at")
    @classmethod
    def _naive(cls, v):
        return to_naive_utc(v)


class AliasIn(BaseModel):
    alias: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class UploadSignIn(BaseModel):
    owner_type: Literal["application", "alumnus"]
    owner_id: int
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    content_type: str
    size_bytes: int


class ReplayIn(BaseModel):
    consumer: str = "notifier"
    mode: Literal["bookmark", "start", "time"] = "bookmark"
    from_time: Optional[datetime] = None

    @field_validator("from_time")
    @classmethod
    def _naive(cls, v):
        return to_naive_utc(v)
