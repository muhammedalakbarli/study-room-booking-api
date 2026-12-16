from fastapi.testclient import TestClient

from tests.helpers import booking_payload, working_day


def test_overlapping_booking_of_same_room_is_409(client: TestClient) -> None:
    assert client.post("/bookings", json=booking_payload()).status_code == 201
    response = client.post(
        "/bookings",
        json=booking_payload(student_email="other@qu.edu.az", start_time="11:30", end_time="12:30", party_size=1),
    )
    assert response.status_code == 409
    assert "already booked from 10:00 to 12:00" in response.json()["detail"]


def test_back_to_back_bookings_are_allowed(client: TestClient) -> None:
    assert client.post("/bookings", json=booking_payload()).status_code == 201
    response = client.post(
        "/bookings",
        json=booking_payload(student_email="other@qu.edu.az", start_time="12:00", end_time="13:00", party_size=1),
    )
    assert response.status_code == 201


def test_same_time_in_another_room_or_library_is_allowed(client: TestClient) -> None:
    assert client.post("/bookings", json=booking_payload()).status_code == 201
    other_room = booking_payload(room_number=2, student_email="a@qu.edu.az")
    other_library = booking_payload(library="economics", student_email="b@qu.edu.az")
    assert client.post("/bookings", json=other_room).status_code == 201
    assert client.post("/bookings", json=other_library).status_code == 201


def test_cancelled_booking_frees_the_room(client: TestClient) -> None:
    booking_id = client.post("/bookings", json=booking_payload()).json()["id"]
    assert client.patch(f"/bookings/{booking_id}", json={"status": "cancelled"}).status_code == 200
    response = client.post("/bookings", json=booking_payload(student_email="other@qu.edu.az"))
    assert response.status_code == 201


def test_one_booking_per_student_per_day(client: TestClient) -> None:
    assert client.post("/bookings", json=booking_payload()).status_code == 201
    response = client.post("/bookings", json=booking_payload(room_number=3, start_time="15:00", end_time="16:00"))
    assert response.status_code == 409
    assert "only one booking per student per day" in response.json()["detail"]
    # The next working day is fine.
    next_day = booking_payload(booking_date=working_day(2).isoformat())
    assert client.post("/bookings", json=next_day).status_code == 201


def test_student_is_blocked_after_three_no_shows(client: TestClient) -> None:
    for n in (1, 2, 3):
        booking_id = client.post("/bookings", json=booking_payload(booking_date=working_day(n).isoformat())).json()["id"]
        assert client.patch(f"/bookings/{booking_id}", json={"status": "no_show"}).status_code == 200

    response = client.post("/bookings", json=booking_payload(booking_date=working_day(4).isoformat()))
    assert response.status_code == 403
    assert "blocked after 3 no-shows" in response.json()["detail"]

    # Other students are not affected.
    other = booking_payload(booking_date=working_day(4).isoformat(), student_email="other@qu.edu.az")
    assert client.post("/bookings", json=other).status_code == 201
