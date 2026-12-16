from fastapi.testclient import TestClient

from tests.helpers import booking_payload, working_day


def create(client: TestClient, **overrides: object) -> int:
    response = client.post("/bookings", json=booking_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_check_in(client: TestClient) -> None:
    booking_id = create(client)
    response = client.patch(f"/bookings/{booking_id}", json={"status": "checked_in"})
    assert response.status_code == 200
    assert response.json()["status"] == "checked_in"


def test_final_status_cannot_change(client: TestClient) -> None:
    booking_id = create(client)
    client.patch(f"/bookings/{booking_id}", json={"status": "cancelled"})
    response = client.patch(f"/bookings/{booking_id}", json={"status": "checked_in"})
    assert response.status_code == 409
    assert response.json()["detail"] == "Status cannot change from 'cancelled' to 'checked_in'"


def test_reschedule(client: TestClient) -> None:
    booking_id = create(client)
    response = client.patch(
        f"/bookings/{booking_id}",
        json={"booking_date": working_day(3).isoformat(), "start_time": "15:00", "end_time": "16:30"},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["start_time"], body["end_time"], body["duration_minutes"]) == ("15:00:00", "16:30:00", 90)
    assert body["note"] == "Physics lab report"  # untouched fields keep their value


def test_moving_a_booking_within_its_own_slot_is_not_a_clash(client: TestClient) -> None:
    booking_id = create(client)
    response = client.patch(f"/bookings/{booking_id}", json={"start_time": "10:30", "end_time": "12:00"})
    assert response.status_code == 200


def test_reschedule_into_taken_slot_is_409(client: TestClient) -> None:
    create(client)
    other_id = create(client, student_email="other@qu.edu.az", start_time="13:00", end_time="14:00", party_size=1)
    response = client.patch(f"/bookings/{other_id}", json={"start_time": "11:00", "end_time": "12:00"})
    assert response.status_code == 409


def test_update_reruns_all_rules(client: TestClient) -> None:
    booking_id = create(client)  # party of 2, 2 hours
    response = client.patch(f"/bookings/{booking_id}", json={"party_size": 1})
    assert response.status_code == 422
    assert "a party of 1 may book at most 60 minutes" in response.json()["detail"][0]["msg"]


def test_only_booked_bookings_can_be_edited(client: TestClient) -> None:
    booking_id = create(client)
    client.patch(f"/bookings/{booking_id}", json={"status": "checked_in"})
    response = client.patch(f"/bookings/{booking_id}", json={"note": "late change"})
    assert response.status_code == 409


def test_empty_or_unknown_update_is_422(client: TestClient) -> None:
    booking_id = create(client)
    assert client.patch(f"/bookings/{booking_id}", json={}).status_code == 422
    assert client.patch(f"/bookings/{booking_id}", json={"student_email": "x@qu.edu.az"}).status_code == 422


def test_update_unknown_id_is_404(client: TestClient) -> None:
    assert client.patch("/bookings/999", json={"status": "cancelled"}).status_code == 404


def test_failed_update_changes_nothing(client: TestClient) -> None:
    booking_id = create(client)
    before = client.get(f"/bookings/{booking_id}").json()
    client.patch(f"/bookings/{booking_id}", json={"start_time": "17:00", "end_time": "19:00"})
    assert client.get(f"/bookings/{booking_id}").json() == before
