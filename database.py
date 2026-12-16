"""SQLite access: connections, table creation and every SQL query.

No ORM: each query is written by hand. Values are never put into the SQL
text; they are passed separately through ? or :name placeholders, so
SQLite always treats them as data.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import time
from typing import Annotated, Any

import aiosqlite
from fastapi import Depends

from config import settings
from schemas import BookingCreate

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    library          TEXT    NOT NULL CHECK (library IN ('main', 'economics')),
    room_number      INTEGER NOT NULL CHECK (room_number BETWEEN 1 AND 3),
    student_email    TEXT    NOT NULL,
    party_size       INTEGER NOT NULL CHECK (party_size BETWEEN 1 AND 8),
    booking_date     TEXT    NOT NULL,  -- YYYY-MM-DD
    start_time       TEXT    NOT NULL,  -- HH:MM
    end_time         TEXT    NOT NULL,  -- HH:MM
    note             TEXT,
    status           TEXT    NOT NULL DEFAULT 'booked'
                     CHECK (status IN ('booked', 'checked_in', 'no_show', 'cancelled')),
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (start_time < end_time)
);

CREATE INDEX IF NOT EXISTS idx_bookings_room_day ON bookings (library, room_number, booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_student_day ON bookings (student_email, booking_date);
"""


def _hhmm(value: time) -> str:
    # Zero-padded "09:30" strings sort in time order, so SQL can compare them with < and >.
    return value.strftime("%H:%M")


# --- connections -----------------------------------------------------------


async def connect() -> aiosqlite.Connection:
    # isolation_level=None: no hidden transactions; we open them ourselves
    # with transaction() below when several statements must act as one.
    db = await aiosqlite.connect(settings.database_path, isolation_level=None)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA busy_timeout = 5000")
    return db


async def init_db() -> None:
    """Create the table and indexes if they do not exist yet (runs on startup)."""
    db = await connect()
    try:
        await db.execute("PRAGMA journal_mode = WAL")
        await db.executescript(SCHEMA)
    finally:
        await db.close()


async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    """FastAPI dependency: one connection per request, always closed afterwards."""
    db = await connect()
    try:
        yield db
    finally:
        await db.close()


Db = Annotated[aiosqlite.Connection, Depends(get_db)]


@asynccontextmanager
async def transaction(db: aiosqlite.Connection) -> AsyncIterator[None]:
    """Run a check-then-write sequence as one unit.

    BEGIN IMMEDIATE takes SQLite's write lock before the checks run, so two
    requests cannot both see a room as free and then both book it.
    """
    await db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        await db.execute("ROLLBACK")
        raise
    await db.execute("COMMIT")


# --- queries ---------------------------------------------------------------


async def insert_booking(db: aiosqlite.Connection, booking: BookingCreate) -> int:
    cursor = await db.execute(
        """
        INSERT INTO bookings (library, room_number, student_email, party_size,
                              booking_date, start_time, end_time, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            booking.library,
            booking.room_number,
            booking.student_email,
            booking.party_size,
            booking.booking_date.isoformat(),
            _hhmm(booking.start_time),
            _hhmm(booking.end_time),
            booking.note,
        ),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return an id for the new booking")
    return cursor.lastrowid


async def fetch_booking(db: aiosqlite.Connection, booking_id: int) -> dict[str, Any] | None:
    cursor = await db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,))
    row = await cursor.fetchone()
    return dict(row) if row is not None else None


async def list_bookings(
    db: aiosqlite.Connection,
    *,
    library: str | None,
    room_number: int | None,
    booking_date: str | None,
    student_email: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    # One fixed query for every combination of filters: "(:x IS NULL OR col = :x)"
    # switches a filter off when its value is None, so no SQL is ever assembled
    # from pieces.
    cursor = await db.execute(
        """
        SELECT * FROM bookings
        WHERE (:library IS NULL OR library = :library)
          AND (:room_number IS NULL OR room_number = :room_number)
          AND (:booking_date IS NULL OR booking_date = :booking_date)
          AND (:student_email IS NULL OR student_email = :student_email)
          AND (:status IS NULL OR status = :status)
        ORDER BY booking_date, start_time, id
        LIMIT :limit OFFSET :offset
        """,
        {
            "library": library,
            "room_number": room_number,
            "booking_date": booking_date,
            "student_email": student_email,
            "status": status,
            "limit": limit,
            "offset": offset,
        },
    )
    return [dict(row) for row in await cursor.fetchall()]


async def update_booking_details(db: aiosqlite.Connection, booking_id: int, booking: BookingCreate) -> None:
    await db.execute(
        """
        UPDATE bookings
        SET library = ?, room_number = ?, party_size = ?, booking_date = ?,
            start_time = ?, end_time = ?, note = ?
        WHERE id = ?
        """,
        (
            booking.library,
            booking.room_number,
            booking.party_size,
            booking.booking_date.isoformat(),
            _hhmm(booking.start_time),
            _hhmm(booking.end_time),
            booking.note,
            booking_id,
        ),
    )


async def update_booking_status(db: aiosqlite.Connection, booking_id: int, status: str) -> None:
    await db.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))


async def delete_booking(db: aiosqlite.Connection, booking_id: int) -> bool:
    """Return True if a row was deleted, False if no booking had that id."""
    cursor = await db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    return cursor.rowcount > 0


async def find_room_clash(
    db: aiosqlite.Connection, booking: BookingCreate, exclude_id: int | None
) -> dict[str, Any] | None:
    """Active booking of the same room whose time overlaps the given one, if any.

    Two intervals overlap when each starts before the other ends. A booking
    ending at 11:00 and one starting at 11:00 do not overlap.
    """
    cursor = await db.execute(
        """
        SELECT id, start_time, end_time FROM bookings
        WHERE library = :library
          AND room_number = :room_number
          AND booking_date = :booking_date
          AND status IN ('booked', 'checked_in')
          AND start_time < :end_time
          AND end_time > :start_time
          AND (:exclude_id IS NULL OR id != :exclude_id)
        ORDER BY start_time
        LIMIT 1
        """,
        {
            "library": booking.library,
            "room_number": booking.room_number,
            "booking_date": booking.booking_date.isoformat(),
            "start_time": _hhmm(booking.start_time),
            "end_time": _hhmm(booking.end_time),
            "exclude_id": exclude_id,
        },
    )
    row = await cursor.fetchone()
    return dict(row) if row is not None else None


async def find_student_booking_on_day(
    db: aiosqlite.Connection, student_email: str, booking_date: str, exclude_id: int | None
) -> int | None:
    """Id of the student's other active booking on that day, if any."""
    cursor = await db.execute(
        """
        SELECT id FROM bookings
        WHERE student_email = :student_email
          AND booking_date = :booking_date
          AND status IN ('booked', 'checked_in')
          AND (:exclude_id IS NULL OR id != :exclude_id)
        LIMIT 1
        """,
        {"student_email": student_email, "booking_date": booking_date, "exclude_id": exclude_id},
    )
    row = await cursor.fetchone()
    return row["id"] if row is not None else None


async def count_no_shows(db: aiosqlite.Connection, student_email: str) -> int:
    cursor = await db.execute(
        "SELECT COUNT(*) FROM bookings WHERE student_email = ? AND status = 'no_show'",
        (student_email,),
    )
    row = await cursor.fetchone()
    return row[0] if row is not None else 0
