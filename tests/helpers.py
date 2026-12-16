from datetime import date, timedelta
from typing import Any

import rules

TOKEN = "test-token"


def working_day(n: int = 1) -> date:
    """The n-th Monday-to-Friday date after today (library time)."""
    day = rules.now_local().date()
    found = 0
    while found < n:
        day += timedelta(days=1)
        if day.weekday() < 5:
            found += 1
    return day


def next_saturday() -> date:
    day = rules.now_local().date() + timedelta(days=1)
    while day.weekday() != 5:
        day += timedelta(days=1)
    return day


def booking_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "library": "main",
        "room_number": 1,
        "student_email": "nigar.hasanova@qu.edu.az",
        "party_size": 2,
        "booking_date": working_day(1).isoformat(),
        "start_time": "10:00",
        "end_time": "12:00",
        "note": "Physics lab report",
    }
    payload.update(overrides)
    return payload
