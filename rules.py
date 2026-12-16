"""Booking rules of the university library, in one place.

The numbers come from the library's written requirements for the reading
rooms. If the library changes a rule, only this file changes.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

LIBRARY_TIMEZONE = ZoneInfo("Asia/Baku")

ROOMS_PER_LIBRARY = 3  # each library building has three reading rooms
ROOM_CAPACITY = 8  # maximum students in one room
OPENING_TIME = time(9, 0)
CLOSING_TIME = time(18, 0)
SLOT_MINUTES = 30  # bookings start and end on :00 or :30
MAX_DAYS_AHEAD = 14  # how far ahead a room can be booked
NO_SHOW_LIMIT = 3  # a student with this many no-shows is blocked
EMAIL_DOMAIN = "qu.edu.az"  # only university accounts may book


def max_duration_minutes(party_size: int) -> int:
    """Longest allowed booking: 1 student 1 h, 2 students 2 h, 3 students 3 h, 4+ students 4 h."""
    return 60 * min(party_size, 4)


def now_local() -> datetime:
    """Current date and time at the library, whatever time zone the server uses."""
    return datetime.now(LIBRARY_TIMEZONE)


def next_working_day() -> date:
    """First Monday-to-Friday date after today (used for the Swagger example)."""
    day = now_local().date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day
