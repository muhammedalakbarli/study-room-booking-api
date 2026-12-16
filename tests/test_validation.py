from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import rules
from tests.helpers import booking_payload, next_saturday, working_day


def error_messages(response_json: dict) -> str:
    return " | ".join(error["msg"] for error in response_json["detail"])


def test_valid_booking_is_created(client: TestClient) -> None:
    response = client.post("/bookings", json=booking_payload(student_email="  Nigar.Hasanova@QU.edu.az "))
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["status"] == "booked"
    assert body["student_email"] == "nigar.hasanova@qu.edu.az"  # trimmed and lower-cased
    assert body["duration_minutes"] == 120
    assert body["start_time"] == "10:00:00"


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"student_email": "nigar@gmail.com"}, "@qu.edu.az"),
        ({"library": "central"}, "'main' or 'economics'"),
        ({"room_number": 4}, "less than or equal to 3"),
        ({"party_size": 0}, "greater than or equal to 1"),
        ({"party_size": 9, "end_time": "11:00"}, "less than or equal to 8"),
        ({"booking_date": "17-12-2026"}, "valid date"),
        ({"start_time": "10:15"}, ":00 or :30"),
        ({"start_time": "12:00", "end_time": "11:00"}, "end_time must be after start_time"),
        ({"start_time": "08:30", "end_time": "09:30"}, "09:00-18:00"),
        ({"start_time": "17:00", "end_time": "18:30"}, "09:00-18:00"),
        ({"party_size": 1, "start_time": "10:00", "end_time": "11:30"}, "a party of 1 may book at most 60 minutes"),
        ({"party_size": 6, "start_time": "09:00", "end_time": "13:30"}, "a party of 6 may book at most 240 minutes"),
        ({"note": "x" * 201}, "at most 200 characters"),
        ({"id": 7}, "Extra inputs are not permitted"),
        ({"status": "checked_in"}, "Extra inputs are not permitted"),
    ],
)
def test_invalid_input_is_rejected_with_422(client: TestClient, overrides: dict, expected: str) -> None:
    response = client.post("/bookings", json=booking_payload(**overrides))
    assert response.status_code == 422
    assert expected in error_messages(response.json())


@pytest.mark.parametrize("missing", ["library", "room_number", "student_email", "party_size", "booking_date", "start_time", "end_time"])
def test_required_fields(client: TestClient, missing: str) -> None:
    payload = booking_payload()
    del payload[missing]
    response = client.post("/bookings", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", missing]


def test_past_date_is_rejected(client: TestClient) -> None:
    yesterday = rules.now_local().date() - timedelta(days=1)
    response = client.post("/bookings", json=booking_payload(booking_date=yesterday.isoformat()))
    assert response.status_code == 422
    assert "cannot be in the past" in error_messages(response.json())


def test_weekend_is_rejected(client: TestClient) -> None:
    response = client.post("/bookings", json=booking_payload(booking_date=next_saturday().isoformat()))
    assert response.status_code == 422
    assert "closed at weekends" in error_messages(response.json())


def test_too_far_ahead_is_rejected(client: TestClient) -> None:
    far = working_day(15)  # 15 working days is always more than 14 calendar days
    response = client.post("/bookings", json=booking_payload(booking_date=far.isoformat()))
    assert response.status_code == 422
    assert "14 days ahead" in error_messages(response.json())


def test_limits_scale_with_party_size(client: TestClient) -> None:
    # 4 students may book the full 4 hours; 2 students exactly 2 hours.
    four = client.post("/bookings", json=booking_payload(party_size=4, start_time="09:00", end_time="13:00"))
    two = client.post(
        "/bookings",
        json=booking_payload(room_number=2, student_email="s2@qu.edu.az", start_time="14:00", end_time="16:00"),
    )
    assert four.status_code == 201
    assert two.status_code == 201
