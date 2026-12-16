"""HTTP endpoints for /bookings.

Each handler only translates HTTP into a service call; the rules live in
services/bookings.py. The token check is attached to the whole router, so
no endpoint here can be reached without a valid X-Token.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, status

from auth import verify_token
from database import Db
from schemas import BookingCreate, BookingResponse, BookingStatus, BookingUpdate, ErrorResponse, Library, MessageResponse
from services import bookings as booking_service

router = APIRouter(
    prefix="/bookings",
    tags=["bookings"],
    dependencies=[Depends(verify_token)],
    responses={401: {"model": ErrorResponse, "description": "X-Token header missing or wrong"}},
)

BookingId = Annotated[int, Path(ge=1, description="Booking id returned when the booking was created")]

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": ErrorResponse, "description": "No booking has this id"}}
CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"model": ErrorResponse, "description": "Room already taken, student already booked that day, or status change not allowed"}
}


@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Book a reading room",
    responses={403: {"model": ErrorResponse, "description": "Student blocked after repeated no-shows"}, **CONFLICT},
)
async def create_booking(booking: BookingCreate, db: Db) -> BookingResponse:
    return await booking_service.create_booking(db, booking)


@router.get("", response_model=list[BookingResponse], summary="List bookings, optionally filtered")
async def list_bookings(
    db: Db,
    library: Library | None = None,
    room_number: Annotated[int | None, Query(ge=1, le=3)] = None,
    booking_date: date | None = None,
    student_email: str | None = None,
    booking_status: Annotated[BookingStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[BookingResponse]:
    return await booking_service.list_bookings(
        db,
        library=library,
        room_number=room_number,
        booking_date=booking_date.isoformat() if booking_date else None,
        student_email=student_email,
        status=booking_status,
        limit=limit,
        offset=offset,
    )


@router.get("/{booking_id}", response_model=BookingResponse, summary="Get one booking", responses=NOT_FOUND)
async def get_booking(booking_id: BookingId, db: Db) -> BookingResponse:
    return await booking_service.get_booking(db, booking_id)


@router.patch(
    "/{booking_id}",
    response_model=BookingResponse,
    summary="Change a booking or its status",
    responses={**NOT_FOUND, **CONFLICT},
)
async def update_booking(booking_id: BookingId, changes: BookingUpdate, db: Db) -> BookingResponse:
    return await booking_service.update_booking(db, booking_id, changes)


@router.delete("/{booking_id}", response_model=MessageResponse, summary="Delete a booking", responses=NOT_FOUND)
async def delete_booking(booking_id: BookingId, db: Db) -> MessageResponse:
    await booking_service.delete_booking(db, booking_id)
    return MessageResponse(detail=f"Booking {booking_id} deleted")
