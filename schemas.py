"""Pydantic models: what the API accepts and what it returns.

BookingCreate  - body of POST /bookings (no id, status or created_at)
BookingUpdate  - body of PATCH /bookings/{id} (every field optional)
BookingResponse - what every endpoint returns for a booking (includes id)
"""

import re
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

import rules

Library = Literal["main", "economics"]
BookingStatus = Literal["booked", "checked_in", "no_show", "cancelled"]

EMAIL_PATTERN = re.compile(r"[a-z0-9._%+-]+@" + re.escape(rules.EMAIL_DOMAIN))


def minutes_between(start: time, end: time) -> int:
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)


def _create_example(schema: dict[str, Any]) -> None:
    """Swagger "Try it out" example, dated the next working day so it always validates."""
    schema["examples"] = [
        {
            "library": "main",
            "room_number": 2,
            "student_email": "nigar.hasanova@qu.edu.az",
            "party_size": 3,
            "booking_date": rules.next_working_day().isoformat(),
            "start_time": "10:00",
            "end_time": "12:30",
            "note": "Group project: database design",
        }
    ]


class BookingCreate(BaseModel):
    """A new reading-room booking."""

    # extra="forbid": unknown fields (for example "id") are rejected with 422
    # instead of being silently ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, json_schema_extra=_create_example)

    library: Library = Field(description="Library building: 'main' (main building) or 'economics'.")
    room_number: int = Field(ge=1, le=rules.ROOMS_PER_LIBRARY, description="Reading room inside that library (1-3).")
    student_email: str = Field(max_length=254, description="University e-mail of the student who books the room.")
    party_size: int = Field(ge=1, le=rules.ROOM_CAPACITY, description="How many students will use the room (1-8).")
    booking_date: date = Field(description="A working day (Mon-Fri), today or up to 14 days ahead, as YYYY-MM-DD.")
    start_time: time = Field(description="Start as HH:MM on a :00 or :30 boundary, library local time.")
    end_time: time = Field(description="End as HH:MM on a :00 or :30 boundary, no later than 18:00.")
    note: str | None = Field(default=None, max_length=200, description="Optional short note, e.g. the course or topic.")

    @field_validator("student_email")
    @classmethod
    def email_must_be_university_account(cls, value: str) -> str:
        value = value.lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError(f"must be a university address ending in @{rules.EMAIL_DOMAIN}")
        return value

    @field_validator("booking_date")
    @classmethod
    def date_must_be_bookable(cls, value: date) -> date:
        today = rules.now_local().date()
        if value < today:
            raise ValueError("cannot be in the past")
        if value > today + timedelta(days=rules.MAX_DAYS_AHEAD):
            raise ValueError(f"cannot be more than {rules.MAX_DAYS_AHEAD} days ahead")
        if value.weekday() >= 5:
            raise ValueError("the library is closed at weekends; choose Monday to Friday")
        return value

    @field_validator("start_time", "end_time")
    @classmethod
    def time_must_be_on_slot(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("use library local time without a UTC offset, e.g. 10:30")
        if value.minute % rules.SLOT_MINUTES or value.second or value.microsecond:
            raise ValueError("must be on a :00 or :30 boundary, e.g. 10:00 or 10:30")
        return value

    @model_validator(mode="after")
    def check_time_window(self) -> "BookingCreate":
        # These rules need several fields at once, so they run after the
        # single-field checks above have passed.
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        if self.start_time < rules.OPENING_TIME or self.end_time > rules.CLOSING_TIME:
            raise ValueError("the booking must fit inside library hours, 09:00-18:00")

        duration = minutes_between(self.start_time, self.end_time)
        limit = rules.max_duration_minutes(self.party_size)
        if duration > limit:
            raise ValueError(
                f"a party of {self.party_size} may book at most {limit} minutes; {duration} were requested"
            )

        now = rules.now_local()
        if self.booking_date == now.date() and self.start_time <= now.time():
            raise ValueError("start_time has already passed today")
        return self


class BookingUpdate(BaseModel):
    """Fields to change on an existing booking; send only what changes.

    Changing any detail re-runs every rule of BookingCreate on the result.
    The student e-mail cannot be changed: make a new booking instead.
    """

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [{"status": "checked_in"}, {"start_time": "11:00", "end_time": "12:00"}]},
    )

    library: Library | None = None
    room_number: int | None = Field(default=None, ge=1, le=rules.ROOMS_PER_LIBRARY)
    party_size: int | None = Field(default=None, ge=1, le=rules.ROOM_CAPACITY)
    booking_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    note: str | None = Field(default=None, max_length=200)
    status: BookingStatus | None = Field(
        default=None, description="booked -> checked_in, no_show or cancelled. The last three are final."
    )

    @model_validator(mode="after")
    def at_least_one_field(self) -> "BookingUpdate":
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        return self


class BookingResponse(BaseModel):
    """A stored booking as returned by the API."""

    id: int
    library: Library
    room_number: int
    student_email: str
    party_size: int
    booking_date: date
    start_time: time
    end_time: time
    note: str | None
    status: BookingStatus
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def duration_minutes(self) -> int:
        return minutes_between(self.start_time, self.end_time)


class MessageResponse(BaseModel):
    detail: str


class ErrorResponse(BaseModel):
    """Shape of every error body (401, 403, 404, 409)."""

    detail: str
