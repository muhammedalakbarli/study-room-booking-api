"""Application entry point: creates the app and wires everything together.

Run with:  uvicorn main:app --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from config import settings
from database import init_db
from exceptions import BookingError
from middleware import log_requests
from routers import bookings

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await init_db()  # creates bookings.db and the table on first start
    yield


app = FastAPI(
    title="Study Room Booking API",
    version="1.0.0",
    summary="Bookings for the reading rooms of the university libraries.",
    description=(
        "Every `/bookings` endpoint needs the `X-Token` header. "
        "Click **Authorize** and paste the token before using *Try it out*."
    ),
    lifespan=lifespan,
)

app.middleware("http")(log_requests)
app.include_router(bookings.router)


@app.exception_handler(BookingError)
async def handle_booking_error(request: Request, exc: BookingError) -> JSONResponse:
    """Turn a business-rule error from the service layer into an HTTP response."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health", tags=["health"], summary="Liveness check (no token needed)")
async def health() -> dict[str, str]:
    return {"status": "ok"}
