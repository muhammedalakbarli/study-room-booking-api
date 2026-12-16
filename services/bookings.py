"""Business rules for bookings.

The router only deals with HTTP and database.py only runs SQL; the
decisions sit here: room clashes, one booking per student per day,
blocking after repeated no-shows, and which status changes are allowed.
"""

from typing import Any

import aiosqlite
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

import database
import rules
from exceptions import BookingConflictError, BookingNotFoundError, StudentBlockedError
from schemas import BookingCreate, BookingResponse, BookingStatus, BookingUpdate, Library

# A booking starts as "booked"; the other three states are final.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "booked": {"checked_in", "no_show", "cancelled"},
    "checked_in": set(),
    "no_show": set(),
    "cancelled": set(),
}


async def create_booking(db: aiosqlite.Connection, booking: BookingCreate) -> BookingResponse:
    async with database.transaction(db):
        await _ensure_student_not_blocked(db, booking.student_email)
        await _ensure_no_conflicts(db, booking, exclude_id=None)
        booking_id = await database.insert_booking(db, booking)
        saved = await _get_existing(db, booking_id)
    return BookingResponse.model_validate(saved)


async def list_bookings(
    db: aiosqlite.Connection,
    *,
    library: Library | None,
    room_number: int | None,
    booking_date: str | None,
    student_email: str | None,
    status: BookingStatus | None,
    limit: int,
    offset: int,
) -> list[BookingResponse]:
    rows = await database.list_bookings(
        db,
        library=library,
        room_number=room_number,
        booking_date=booking_date,
        # e-mails are stored in lower case, so the filter must be too
        student_email=student_email.strip().lower() if student_email else None,
        status=status,
        limit=limit,
        offset=offset,
    )
    return [BookingResponse.model_validate(row) for row in rows]


async def get_booking(db: aiosqlite.Connection, booking_id: int) -> BookingResponse:
    return BookingResponse.model_validate(await _get_existing(db, booking_id))


async def update_booking(db: aiosqlite.Connection, booking_id: int, changes: BookingUpdate) -> BookingResponse:
    updates = changes.model_dump(exclude_unset=True)
    new_status = updates.pop("status", None)

    async with database.transaction(db):
        current = await _get_existing(db, booking_id)

        if updates:
            if current["status"] != "booked":
                raise BookingConflictError(
                    f"Only bookings with status 'booked' can be changed; this one is '{current['status']}'"
                )
            # Apply the changes on top of the stored booking, then check the
            # result exactly like a brand-new booking.
            merged = {name: current[name] for name in BookingCreate.model_fields} | updates
            details = _validate_as_new_booking(merged)
            await _ensure_no_conflicts(db, details, exclude_id=booking_id)
            await database.update_booking_details(db, booking_id, details)

        if new_status is not None and new_status != current["status"]:
            if new_status not in ALLOWED_TRANSITIONS[current["status"]]:
                raise BookingConflictError(
                    f"Status cannot change from '{current['status']}' to '{new_status}'"
                )
            await database.update_booking_status(db, booking_id, new_status)

        updated = await _get_existing(db, booking_id)
    return BookingResponse.model_validate(updated)


async def delete_booking(db: aiosqlite.Connection, booking_id: int) -> None:
    if not await database.delete_booking(db, booking_id):
        raise BookingNotFoundError(f"Booking with id {booking_id} was not found")


# --- helpers ---------------------------------------------------------------


async def _get_existing(db: aiosqlite.Connection, booking_id: int) -> dict[str, Any]:
    booking = await database.fetch_booking(db, booking_id)
    if booking is None:
        raise BookingNotFoundError(f"Booking with id {booking_id} was not found")
    return booking


async def _ensure_student_not_blocked(db: aiosqlite.Connection, student_email: str) -> None:
    no_shows = await database.count_no_shows(db, student_email)
    if no_shows >= rules.NO_SHOW_LIMIT:
        raise StudentBlockedError(
            f"{student_email} is blocked after {no_shows} no-shows; the library staff must unblock the account"
        )


async def _ensure_no_conflicts(db: aiosqlite.Connection, booking: BookingCreate, exclude_id: int | None) -> None:
    clash = await database.find_room_clash(db, booking, exclude_id)
    if clash is not None:
        raise BookingConflictError(
            f"Room {booking.room_number} of the {booking.library} library is already booked "
            f"from {clash['start_time']} to {clash['end_time']} on {booking.booking_date}"
        )

    other = await database.find_student_booking_on_day(
        db, booking.student_email, booking.booking_date.isoformat(), exclude_id
    )
    if other is not None:
        raise BookingConflictError(
            f"{booking.student_email} already has booking {other} on {booking.booking_date}; "
            "only one booking per student per day is allowed"
        )


def _validate_as_new_booking(data: dict[str, Any]) -> BookingCreate:
    """Validate merged PATCH data with BookingCreate; report failures as a normal 422."""
    try:
        return BookingCreate.model_validate(data)
    except ValidationError as exc:
        errors = [{**error, "loc": ("body", *error["loc"])} for error in exc.errors(include_url=False)]
        raise RequestValidationError(errors) from exc
