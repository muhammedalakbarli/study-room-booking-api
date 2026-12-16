import asyncio
from pathlib import Path

import httpx
import pytest

from config import settings
from database import init_db
from main import app
from tests.helpers import TOKEN, booking_payload


async def book_same_slot_in_parallel(requests: int) -> list[int]:
    await init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers={"X-Token": TOKEN}) as client:
        responses = await asyncio.gather(
            *(client.post("/bookings", json=booking_payload(student_email=f"s{i}@qu.edu.az")) for i in range(requests))
        )
    return sorted(response.status_code for response in responses)


def test_parallel_requests_cannot_double_book_a_room(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "race.db"))
    monkeypatch.setattr(settings, "api_token", TOKEN)

    status_codes = asyncio.run(book_same_slot_in_parallel(10))

    assert status_codes == [201] + [409] * 9
