import logging

import pytest
from fastapi.testclient import TestClient

from tests.helpers import booking_payload


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/bookings"), ("get", "/bookings/1"), ("patch", "/bookings/1"), ("delete", "/bookings/1")],
)
def test_every_bookings_endpoint_needs_token(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path, headers={"X-Token": ""})
    assert response.status_code == 401
    assert response.json() == {"detail": "Missing or invalid X-Token header"}


def test_missing_header_is_401_not_422(client: TestClient) -> None:
    del client.headers["X-Token"]
    response = client.post("/bookings", json=booking_payload())
    assert response.status_code == 401


def test_wrong_token_is_401(client: TestClient) -> None:
    response = client.get("/bookings", headers={"X-Token": "wrong-token"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "APIKey"


def test_health_and_docs_are_public(client: TestClient) -> None:
    del client.headers["X-Token"]
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_requests_are_logged_with_status_and_duration(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="booking_api.requests"):
        response = client.get("/bookings/12345")
    assert response.status_code == 404
    assert "X-Process-Time-Ms" in response.headers
    messages = [r.getMessage() for r in caplog.records if r.name == "booking_api.requests"]
    assert any(m.startswith("GET /bookings/12345 -> 404 (") and m.endswith(" ms)") for m in messages)
