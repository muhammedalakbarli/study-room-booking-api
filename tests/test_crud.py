from fastapi.testclient import TestClient

from tests.helpers import booking_payload, working_day


def test_list_is_empty_array_when_no_bookings(client: TestClient) -> None:
    response = client.get("/bookings")
    assert response.status_code == 200
    assert response.json() == []


def test_get_by_id_and_404(client: TestClient) -> None:
    created = client.post("/bookings", json=booking_payload()).json()
    assert client.get(f"/bookings/{created['id']}").json() == created

    response = client.get("/bookings/999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Booking with id 999 was not found"}


def test_non_integer_id_is_422(client: TestClient) -> None:
    assert client.get("/bookings/abc").status_code == 422
    assert client.get("/bookings/0").status_code == 422


def test_list_filters_and_order(client: TestClient) -> None:
    day1, day2 = working_day(1).isoformat(), working_day(2).isoformat()
    client.post("/bookings", json=booking_payload(booking_date=day2, start_time="14:00", end_time="15:00"))
    client.post("/bookings", json=booking_payload(booking_date=day1, student_email="b@qu.edu.az", library="economics"))
    client.post("/bookings", json=booking_payload(booking_date=day1, student_email="c@qu.edu.az", start_time="09:00", end_time="10:00"))

    all_dates = [(b["booking_date"], b["start_time"]) for b in client.get("/bookings").json()]
    assert all_dates == sorted(all_dates)

    assert len(client.get("/bookings", params={"library": "economics"}).json()) == 1
    assert len(client.get("/bookings", params={"booking_date": day1}).json()) == 2
    assert len(client.get("/bookings", params={"student_email": "B@qu.edu.az"}).json()) == 1
    assert len(client.get("/bookings", params={"status": "booked", "room_number": 1}).json()) == 3
    assert len(client.get("/bookings", params={"limit": 2}).json()) == 2
    assert len(client.get("/bookings", params={"limit": 2, "offset": 2}).json()) == 1
    assert client.get("/bookings", params={"status": "lost"}).status_code == 422


def test_filter_value_is_treated_as_data_not_sql(client: TestClient) -> None:
    client.post("/bookings", json=booking_payload())
    response = client.get("/bookings", params={"student_email": "' OR '1'='1"})
    assert response.status_code == 200
    assert response.json() == []
    assert len(client.get("/bookings").json()) == 1  # table is untouched


def test_delete(client: TestClient) -> None:
    booking_id = client.post("/bookings", json=booking_payload()).json()["id"]
    response = client.delete(f"/bookings/{booking_id}")
    assert response.status_code == 200
    assert response.json() == {"detail": f"Booking {booking_id} deleted"}
    assert client.get(f"/bookings/{booking_id}").status_code == 404
    assert client.delete(f"/bookings/{booking_id}").status_code == 404


def test_ids_are_not_reused_after_delete(client: TestClient) -> None:
    first = client.post("/bookings", json=booking_payload()).json()["id"]
    client.delete(f"/bookings/{first}")
    second = client.post("/bookings", json=booking_payload()).json()["id"]
    assert second == first + 1  # AUTOINCREMENT never hands out a deleted id again


def test_data_survives_a_restart(client: TestClient) -> None:
    created = client.post("/bookings", json=booking_payload()).json()
    with TestClient(client.app, headers=dict(client.headers)) as restarted:
        assert restarted.get(f"/bookings/{created['id']}").json() == created
