"""Runtime settings read from environment variables.

Keeping these out of the code means the same project runs locally, in the
tests and on a server without editing any file.
"""

import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    # Shared secret every client must send in the X-Token header.
    api_token: str = field(default_factory=lambda: os.getenv("API_TOKEN", "secret-token-123"))
    # SQLite file; created automatically on first start.
    database_path: str = field(default_factory=lambda: os.getenv("DATABASE_PATH", "bookings.db"))
    # DEBUG, INFO, WARNING, ...
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())


settings = Settings()
