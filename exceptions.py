"""Errors raised by the business rules.

The service layer raises these without knowing anything about HTTP;
main.py turns each one into a JSON response with its status_code.
"""


class BookingError(Exception):
    status_code = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class BookingNotFoundError(BookingError):
    status_code = 404


class BookingConflictError(BookingError):
    """The request is valid on its own but clashes with data already stored."""

    status_code = 409


class StudentBlockedError(BookingError):
    status_code = 403
