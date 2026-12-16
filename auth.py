"""Token check for every /bookings endpoint, implemented as a FastAPI dependency."""

import secrets
from typing import Annotated

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from config import settings

# auto_error=False: a missing header reaches verify_token as None, so we can
# answer 401 ourselves instead of FastAPI's default error.
# Declaring it as APIKeyHeader also adds the "Authorize" button to Swagger UI.
api_key_header = APIKeyHeader(name="X-Token", auto_error=False, description="Shared API token")


async def verify_token(token: Annotated[str | None, Security(api_key_header)]) -> None:
    # compare_digest takes the same time whether the first or the last
    # character differs, so the token cannot be guessed by timing responses.
    if token is None or not secrets.compare_digest(token.encode(), settings.api_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-Token header",
            headers={"WWW-Authenticate": "APIKey"},
        )
