# Study Room Booking API

[![tests](https://github.com/muhammedalakbarli/study-room-booking-api/actions/workflows/tests.yml/badge.svg)](https://github.com/muhammedalakbarli/study-room-booking-api/actions/workflows/tests.yml)

A REST API for booking the reading rooms of a university library, built with **FastAPI**, **Pydantic** and **SQLite** (raw SQL, no ORM).

It manages one resource, **`/bookings`**. It rejects double bookings, enforces the library's opening hours and per-group time limits, keeps every student to one booking a day, and blocks students who repeatedly book a room and don't show up.

---

## 1. The problem

Karabakh University has two libraries, one in the main building and one in the Faculty of Economics building. Each has **three individual reading rooms** that students reserve for study. The library wants these reservations to run automatically, without staff having to check each one. Its written requirements, which I first worked with on an earlier reservation-website project, set the rules:

- Rooms can be booked only during library hours, **09:00 to 18:00**, and only on **working days**.
- The longest booking depends on group size: **1 student → 1 h, 2 → 2 h, 3 → 3 h, 4 or more → 4 h**. A room holds at most **8 students**.
- Only university accounts (**@qu.edu.az**) may book.
- A student who books and doesn't come **3 times** is **blocked** until staff unblock the account.

Done by hand, someone has to compare every request against a paper list or spreadsheet to catch overlaps, wrong durations and repeat no-shows. This API does those checks and gives the website or mobile app a single source of truth. A generic to-do or notes API cannot express these rules: here every field and every validation comes from a real library rule.

## 2. Data model: `bookings`

| Field | Type | Sent by client | Rule | Why it exists |
|---|---|---|---|---|
| `id` | `int` | never | `INTEGER PRIMARY KEY AUTOINCREMENT` | Stable reference; ids of deleted bookings are never reused |
| `library` | `Literal["main", "economics"]` | yes | one of the two buildings | Two libraries, more planned |
| `room_number` | `int` | yes | 1-3 | Each library has 3 reading rooms |
| `student_email` | `str` | yes | must end in `@qu.edu.az`; trimmed and lower-cased | Only university accounts may book; needed for daily limit and no-show tracking |
| `party_size` | `int` | yes | 1-8 | Room capacity; also sets the maximum duration |
| `booking_date` | `date` | yes | Mon-Fri, not in the past, at most 14 days ahead | Library is closed at weekends; stops far-future "reserving" |
| `start_time` | `time` | yes | on a :00/:30 boundary, ≥ 09:00 | 30-minute slot grid, opening hours |
| `end_time` | `time` | yes | on a :00/:30 boundary, ≤ 18:00, after `start_time`, duration ≤ limit for `party_size` | Closing time and the 1h/2h/3h/4h rule |
| `note` | `str \| None` | optional | ≤ 200 characters | Course or topic, useful to staff |
| `status` | `Literal["booked", "checked_in", "no_show", "cancelled"]` | only via `PATCH` | starts as `booked`; only `booked` can change | Check-in and no-show tracking |
| `created_at` | `datetime` | never | set by SQLite (UTC) | Audit trail |
| `duration_minutes` | `int` | never | computed in the response | Convenience for clients |

The same rules are repeated as `CHECK` constraints in the SQL table (`database.py`), so even a bug in the Python code cannot store an impossible row.

## 3. Endpoints

Every `/bookings` endpoint requires the **`X-Token`** header.

| Method | Path | Purpose | Success | Errors |
|---|---|---|---|---|
| `POST` | `/bookings` | Book a room | **201** + saved booking with new `id` | 401, 403, 409, 422 |
| `GET` | `/bookings` | List bookings (filters: `library`, `room_number`, `booking_date`, `student_email`, `status`; paging: `limit`, `offset`) | **200** + JSON array (`[]` if none) | 401, 422 |
| `GET` | `/bookings/{booking_id}` | Get one booking | **200** + booking | 401, 404, 422 |
| `PATCH` | `/bookings/{booking_id}` | Reschedule, or change status (`checked_in`, `no_show`, `cancelled`) | **200** + updated booking | 401, 404, 409, 422 |
| `DELETE` | `/bookings/{booking_id}` | Delete a booking | **200** + `{"detail": "Booking 1 deleted"}` | 401, 404, 422 |
| `GET` | `/health` | Liveness check (no token) | **200** `{"status": "ok"}` | none |

### Error responses

| Situation | Status | Example `detail` |
|---|---|---|
| `X-Token` missing or wrong | **401** | `Missing or invalid X-Token header` |
| Body or parameter fails validation, or contains unknown fields such as `id` | **422** | `Value error, must be a university address ending in @qu.edu.az` |
| Booking id does not exist | **404** | `Booking with id 999 was not found` |
| Room already taken at that time | **409** | `Room 2 of the main library is already booked from 10:00 to 12:30 on 2026-12-17` |
| Student already has a booking that day | **409** | `... only one booking per student per day is allowed` |
| Status change not allowed (e.g. `cancelled → checked_in`) | **409** | `Status cannot change from 'cancelled' to 'checked_in'` |
| Student has 3 no-shows | **403** | `... is blocked after 3 no-shows; the library staff must unblock the account` |

Back-to-back bookings (one ending at 11:00, the next starting at 11:00) are allowed. Cancelled and no-show bookings free the room again.

## 4. Project structure

```
study-room-booking-api/
├── main.py              # creates the app; registers middleware, router, error handler; creates the table on startup
├── config.py            # settings from environment variables (API_TOKEN, DATABASE_PATH, LOG_LEVEL)
├── rules.py             # the library's booking rules (hours, limits, capacity, time zone) in one place
├── schemas.py           # Pydantic models: BookingCreate, BookingUpdate, BookingResponse, ...
├── database.py          # SQLite connection, CREATE TABLE, every SQL query (parameterized)
├── auth.py              # X-Token check (FastAPI dependency)
├── middleware.py        # logging middleware: method, path, status, duration
├── exceptions.py        # business errors (404 / 409 / 403) raised by the service layer
├── routers/
│   ├── __init__.py
│   └── bookings.py      # the /bookings endpoints (HTTP only, no rules)
├── services/
│   ├── __init__.py
│   └── bookings.py      # business logic: clashes, daily limit, no-show block, status changes
├── tests/               # 60 pytest tests
├── screenshots/         # Swagger UI screenshots
├── requirements.txt     # runtime dependencies
├── requirements-dev.txt # + pytest, httpx
├── pyproject.toml       # pytest configuration
├── .env.example
└── .gitignore           # venv/, __pycache__/, *.db, ...
```

Each layer has one job: **router** (HTTP) → **service** (rules) → **database** (SQL). Routers never contain SQL, and the service layer never builds HTTP responses.

## 5. Setup and run

Requires Python 3.10 or newer.

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open **http://127.0.0.1:8000/docs**, click **Authorize**, paste the token and use *Try it out*. The `POST /bookings` example is always dated the next working day, so it can be executed as is.

The database file `bookings.db` and its table are created automatically on first start. The file is not in the repository.

### Token

The default token for local testing is:

```
secret-token-123
```

To use a different one, set the `API_TOKEN` environment variable before starting the server:

```bash
export API_TOKEN=my-own-token          # Windows PowerShell: $env:API_TOKEN="my-own-token"
uvicorn main:app --reload
```

| Variable | Default | Meaning |
|---|---|---|
| `API_TOKEN` | `secret-token-123` | Expected value of the `X-Token` header |
| `DATABASE_PATH` | `bookings.db` | SQLite file |
| `LOG_LEVEL` | `INFO` | Logging level |

### Example requests

```bash
# create (use a working day within the next 14 days)
curl -X POST http://127.0.0.1:8000/bookings \
  -H "X-Token: secret-token-123" -H "Content-Type: application/json" \
  -d '{"library":"main","room_number":2,"student_email":"nigar.hasanova@qu.edu.az",
       "party_size":3,"booking_date":"2026-12-17","start_time":"10:00","end_time":"12:30"}'

# list one day's bookings of the economics library
curl "http://127.0.0.1:8000/bookings?library=economics&booking_date=2026-12-17" -H "X-Token: secret-token-123"

# check in
curl -X PATCH http://127.0.0.1:8000/bookings/1 \
  -H "X-Token: secret-token-123" -H "Content-Type: application/json" -d '{"status":"checked_in"}'
```

### Logging

Every request is logged by `middleware.py`, and the time taken is also returned in the `X-Process-Time-Ms` header:

```
2026-12-16 11:17:15,300 INFO    booking_api.requests: POST /bookings -> 201 (5.2 ms)
2026-12-16 11:17:15,331 INFO    booking_api.requests: GET /bookings/42 -> 404 (2.9 ms)
```

## 6. Tests

```bash
pip install -r requirements-dev.txt
pytest
```

60 tests cover authentication (including that a missing header gives 401, not 422), every validation rule, room clashes, back-to-back bookings, the daily limit, the no-show block, status transitions, filtering and paging, a SQL-injection attempt, deletes and 404s, data surviving a restart, and **10 parallel requests for the same slot** (exactly one succeeds). Each test runs against its own temporary database. GitHub Actions runs the suite on every push, on Linux and Windows with Python 3.10 and 3.13.

## 7. Screenshots (Swagger UI)

| # | Call | Result |
|---|---|---|
| 1 | `POST /bookings` | [201 Created](screenshots/01-post-booking-201.png) |
| 2 | `GET /bookings` | [200 OK, array](screenshots/02-get-bookings-200.png) |
| 3 | `GET /bookings/1` | [200 OK](screenshots/03-get-booking-by-id-200.png) |
| 4 | `DELETE /bookings/2` | [200 OK](screenshots/04-delete-booking-200.png) |
| 5 | `PATCH /bookings/1` (check-in) | [200 OK](screenshots/05-patch-booking-200.png) |
| 6 | `GET /bookings/999` | [404 Not Found](screenshots/06-error-404-not-found.png) |
| 7 | `GET /bookings` without token | [401 Unauthorized](screenshots/07-error-401-missing-token.png) |
| 8 | `POST /bookings` with invalid body | [422 Unprocessable Entity](screenshots/08-error-422-validation.png) |
| 9 | `POST /bookings` for a taken slot | [409 Conflict](screenshots/09-error-409-room-taken.png) |

![Swagger overview](screenshots/00-swagger-overview.png)

<details>
<summary>Show all screenshots inline</summary>

![POST 201](screenshots/01-post-booking-201.png)
![GET list 200](screenshots/02-get-bookings-200.png)
![GET one 200](screenshots/03-get-booking-by-id-200.png)
![DELETE 200](screenshots/04-delete-booking-200.png)
![PATCH 200](screenshots/05-patch-booking-200.png)
![404](screenshots/06-error-404-not-found.png)
![401](screenshots/07-error-401-missing-token.png)
![422](screenshots/08-error-422-validation.png)
![409](screenshots/09-error-409-room-taken.png)

</details>

## 8. Questions

**Why did you choose middleware or a dependency for token authentication? What is one advantage of your choice?**

I used a dependency (`verify_token` in `auth.py`) attached to the whole router with `APIRouter(dependencies=[Depends(verify_token)])`. As a result, every `/bookings` endpoint is protected and `/docs`, `/openapi.json` and `/health` stay public without a list of excluded paths. Declaring the header with `APIKeyHeader` also adds the **Authorize** button to Swagger UI. A dependency can simply `raise HTTPException(401)`. In `BaseHTTPMiddleware` the same raise becomes a 500 unless you build the response yourself.

**Why are parameterized queries safer than building SQL with f-strings? Give an example of an input that could cause harm.**

With placeholders the SQL text and the values go to SQLite separately, so a value is always treated as data and can never change the query. With `f"SELECT * FROM bookings WHERE student_email = '{email}'"`, the input `' OR '1'='1` makes the condition always true and returns every student's bookings. Input like `'; DROP TABLE bookings; --` could destroy data wherever several statements are run together. The filter queries in this project use one fixed SQL string with `(:x IS NULL OR col = :x)`, so no SQL is ever assembled from pieces. `test_filter_value_is_treated_as_data_not_sql` sends the attack string above and gets an empty list back.

**What is the difference between your `BookingCreate` and `BookingResponse` models, and why keep them separate?**

`BookingCreate` is what a client is allowed to send. It has no `id`, `status` or `created_at`, it rejects unknown fields (`extra="forbid"`), and it applies the "must be in the future, inside opening hours" rules. `BookingResponse` is what the server returns: it adds `id`, `status`, `created_at` and the computed `duration_minutes`. It does not re-check the future-date rule, because last week's booking must still be readable. Keeping them separate stops clients from setting server-owned fields (for example marking themselves `checked_in` or choosing an `id`). Each side can also change without breaking the other.

**What happens, step by step, when a client sends `POST /bookings` with a valid token and body? Name each file the request passes through.**

1. Uvicorn passes the request to the app in **`main.py`**. The logging middleware in **`middleware.py`** starts a timer.
2. FastAPI matches the route in **`routers/bookings.py`** and runs the router's dependency `verify_token` from **`auth.py`**, which compares `X-Token` with the token from **`config.py`**.
3. `get_db` in **`database.py`** opens a SQLite connection. The JSON body is validated into `BookingCreate` from **`schemas.py`**, which uses the limits in **`rules.py`**. Any failure returns 422 here.
4. The handler calls `create_booking` in **`services/bookings.py`**. It starts `BEGIN IMMEDIATE`, then checks the no-show count, room clashes and the daily limit with queries from **`database.py`**. A failed check raises an error from **`exceptions.py`**, which the handler in `main.py` turns into 403 or 409.
5. The `INSERT` runs, the new row is read back and the transaction commits. The handler returns a `BookingResponse`, and FastAPI sends it as **201** using `response_model`.
6. The connection is closed. The middleware adds `X-Process-Time-Ms` and logs `POST /bookings -> 201 (… ms)`.

**What was the hardest bug you hit, and how did you fix it?**

The hardest one was a race condition rather than a crash. Checking for a clash and inserting the booking are two separate queries. With async requests, another request can run its check in between, before the first insert, so both see the room as free. I wrote a test that sends 10 bookings for the same room and time at once. Without a transaction, **all 10 were accepted**. Wrapping the check and the insert in `BEGIN IMMEDIATE` (`database.transaction`) takes SQLite's write lock before the check. Now exactly one request gets 201 and the other nine get 409 (`tests/test_concurrency.py`).

## 9. Design notes and limits

- **Time zone.** "Today" and "already passed" are computed in library time (`Asia/Baku`), not server time. `tzdata` is in the requirements because Windows has no built-in time-zone database.
- **`PATCH` re-runs every rule.** Changes are merged into the stored booking and the result is validated as a brand-new `BookingCreate`, so a reschedule can't break a rule that creation enforces. Only `booked` bookings can be edited, and `checked_in`, `no_show` and `cancelled` are final.
- **One token for all clients.** This is enough for a service used by one front-end. Real per-user login (for example university Microsoft accounts) would replace `auth.py` without touching the rest.
- **Out of scope:** a waiting list, QR-code check-in, staff unblocking (today this means deleting or editing the no-show records), and laptop/adapter loans, which the library also wants and would be a second resource.

## 10. AI usage declaration

AI tools were used in this project, as the assignment allows when they are declared:

- **Tool:** Claude Code (Anthropic, model Claude Opus 5.5).
- **What it was used for:** writing the code, the test suite and the script that produced the Swagger screenshots, and drafting this README.
- **Not from AI:** the problem and its rules, which come from the library's own written requirements.
- **Checks:** the app was installed and run with the exact commands in section 5 from a fresh clone, and the full test suite passes.
