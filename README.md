# SeatDesk: A Secured Seat-Booking Desk for Intercity Bus Travel

SeatDesk is a seat-booking backend with a thin browser client for a pilot bus corridor desk. It has a SQLite database layer with a fixed seed data set, a secured REST API (FastAPI), an algorithms toolkit, an offline assistant layer (free-text trip search and policy search) and a plain HTML/CSS/JavaScript client. All data is synthetic and all amounts are in Indian Rupees (INR).

## Run

Commands from a clean clone (Windows cmd shown; on macOS or Linux use `source .venv/bin/activate` and `cp .env.example .env`):

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python load_seed.py
uvicorn main:app --port 8000
```

In a second terminal (with the virtual environment active), serve the client from the `web` folder and open `http://localhost:5500` in the browser (use `localhost`, not `127.0.0.1`, because the API's CORS rule allows exactly that origin):

```
cd web
python -m http.server 5500
```

`python load_seed.py` prints `loaded: users=20 routes=10 trips=50 bookings=110 ledger=102` every time it runs.

To reproduce the verification log: `python run_reports.py` prints the SQL reports R1 to R5, and `python verify.py` replays checkpoints W01 to W28 plus the CORS, token and Part C checks on a freshly loaded database. Both commands run from the repository root. `python verify.py` reloads the database, so run `python load_seed.py` again before the browser steps F1 to F10.

## Configuration

| Key | Meaning |
|---|---|
| DATABASE_URL | Database URL. Defaults to `sqlite:///./seatdesk.db` when the variable is absent. |
| JWT_SECRET | Signing key for login tokens (a development value of at least 32 characters is in `.env.example`). |
| JWT_EXPIRE_MINUTES | Token lifetime in minutes (`60` in `.env.example`). |
| LLM_MODE | `mock` (the default): every assistant call goes through the offline `mock_llm.py`; no key, account or network is needed. |
| GEMINI_API_KEY | Left blank. It is not used in mock mode. |

`.env` is listed in `.gitignore` and is never committed. `.env.example` holds working development values.

Time rules (stale holds, departed trips, refunds) use the fixed desk clock `DESK_NOW = 2026-12-01 09:00:00` from `seed_data.py`, never the computer's clock. Token expiry uses the real wall clock.

To use a hosted PostgreSQL database, install a PostgreSQL driver, set `DATABASE_URL` in `.env` and run `python load_seed.py`. Inserting rows with explicit ids does not advance PostgreSQL id sequences, so after loading run `SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT MAX(id) FROM users));` once per table (users, routes, trips, bookings, ledger), changing the table name. A hosted language model is not wired in; the project runs in mock mode. This project was verified on SQLite only.

## Endpoint table

| Endpoint | Who may call it | Success | Failure cases |
|---|---|---|---|
| GET /health | anyone | 200 | none |
| POST /auth/register | anyone | 201 | 400 email already registered; 422 invalid body |
| POST /auth/login | anyone | 200 | 401 Wrong email or password |
| GET /auth/me | any signed-in user | 200 | 401 missing, invalid or expired token |
| GET /trips | anyone | 200 | 422 invalid query values |
| GET /trips/{trip_id} | anyone | 200 | 404 unknown trip |
| POST /bookings | passenger | 201 | 401, 403, 404, 400, 422 |
| GET /bookings | passenger (own), operator (all) | 200 | 401, 403 for conductor |
| POST /bookings/{booking_id}/pay | owning passenger | 200 | 403, 400, 404 |
| PATCH /bookings/{booking_id}/status | operator, conductor | 200 | 403, 400, 422, 404 |
| POST /bookings/{booking_id}/cancel | owning passenger | 200 | 403, 400, 404 |
| GET /operator/summary | operator | 200 | 401, 403 |
| POST /operator/release-stale-holds | operator | 200 | 401, 403 |
| GET /routes/{route_id}/timetable | anyone | 200 | 404 unknown route, 422 missing operator_a or operator_b |
| POST /ai/search | anyone | 200 | 422 invalid body, 502 empty or invalid model reply |
| GET /advisories/search | anyone | 200 | 422 q missing or shorter than 3 characters, top_k outside 1 to 8 |

## Algorithms

| Function | Time complexity | Approach |
|---|---|---|
| merge_sorted | O(n + m) | two pointers, one pass, no sorting |
| second_highest_fare | O(n) | one pass keeping the largest and second largest distinct values |
| duplicate_bookings | O(n) | one pass with a dictionary of counts |
| pairs_for_budget_nested | O(n squared) | two nested loops |
| pairs_for_budget_hashed | O(n) | one pass with a dictionary of earlier indices |

On the 50 seed fares the nested version made 1225 comparisons (50 x 49 / 2) and the hashed version made 50 lookups. A dictionary lookup does not grow with the list's length because Python finds a key directly from its hash instead of scanning the items one by one.

## Verification log

### Part A: loader (run twice)

```
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

### Part A: SQL reports R1 to R5

```
-- R1: per route, count of non-cancelled bookings, seats and amount
['origin', 'destination', 'bookings', 'seats', 'amount_inr']
('Bengaluru', 'Chennai', 6, 24, 16440)
('Chennai', 'Bengaluru', 9, 21, 12230)
('Bengaluru', 'Hyderabad', 11, 27, 33070)
('Hyderabad', 'Bengaluru', 7, 21, 27900)
('Pune', 'Mumbai', 8, 21, 6620)
('Mumbai', 'Pune', 10, 29, 9730)
('Mumbai', 'Goa', 7, 17, 15450)
('Goa', 'Mumbai', 16, 38, 37440)
('Pune', 'Goa', 8, 24, 22100)
('Hyderabad', 'Pune', 10, 18, 14220)
(10 rows)

-- R2: bus types whose non-cancelled booking amount is above 60000
['bus_type', 'amount_inr']
('AC Seater', 67750)
('AC Sleeper', 70000)
(2 rows)

-- R3: trips with no booking of any status (LEFT JOIN from trips)
['id', 'origin', 'destination', 'bookings']
(13, 'Bengaluru', 'Hyderabad', 0)
(17, 'Hyderabad', 'Bengaluru', 0)
(20, 'Hyderabad', 'Bengaluru', 0)
(50, 'Hyderabad', 'Pune', 0)
(4 rows)

-- R4: held bookings created more than 15 minutes before the desk clock
['id', 'created_at']
(8, '2026-12-01 08:40:00')
(11, '2026-12-01 08:02:00')
(14, '2026-12-01 08:34:00')
(25, '2026-12-01 08:02:00')
(28, '2026-12-01 08:07:00')
(58, '2026-12-01 08:41:00')
(63, '2026-12-01 08:44:00')
(78, '2026-12-01 08:29:00')
(104, '2026-12-01 08:36:00')
(105, '2026-12-01 08:09:00')
(106, '2026-12-01 08:20:00')
(107, '2026-12-01 08:21:00')
(12 rows)

-- R5: ledger entries and totals per entry type
['entry_type', 'entries', 'amount_inr']
('charge', 90, 195670)
('refund', 12, 12965)
(2 rows)
```

R3 interpretation: an INNER JOIN between trips and bookings would return the 46 trips that have at least one booking. COUNT(*) would report 1 for each of the four empty trips instead of 0, because the LEFT JOIN produces one row full of NULLs for them and COUNT(*) counts that row, while COUNT(b.id) ignores the NULL.

### Parts B and C: requests, statuses and key values (W01 to W28 in order, then Part C)

The walkthrough was replayed in order against a freshly loaded database. Tokens differ on every run and are not shown.

```
== Part B walkthrough W01 to W28 ==
W01 GET /health -> 200 {"status":"ok"}
W02 POST /auth/login -> 401 {"detail":"Wrong email or password"}
W03 GET /auth/me (as aarav) -> 200 {"id":5,"email":"aarav@mail.test","full_name":"Aarav Rao","role":"passenger"}
W04 GET /auth/me -> 401
W05 POST /auth/register -> 201 body keys=['access_token', 'token_type']
W06 POST /auth/register -> 400 {"detail":"Email already registered"}
W07 POST /auth/register -> 422
W08 GET /trips -> 200 total=40 page=1 limit=10 ids=[2, 3, 4, 5, 7, 8, 9, 10, 12, 13] first={'id': 2, 'origin': 'Bengaluru', 'destination': 'Chennai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Sleeper', 'fare_inr': 920, 'seats_left': 26} X-Process-Time=0.0728
W09 GET /trips?origin=Pune&destination=Goa -> 200 total=4 page=1 limit=10 ids=[42, 43, 44, 45]
W10 GET /trips?max_fare=600 -> 200 total=12 page=1 limit=10 ids=[5, 8, 9, 10, 22, 23, 24, 25, 27, 28]
W11 GET /trips?origin=pune&destination=goa&max_fare=800 -> 200 total=2 page=1 limit=10 ids=[42, 43]
W12 GET /trips?page=2&limit=15 -> 200 total=40 page=2 limit=15 ids=[20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38]
W13 GET /trips?max_fare=0 -> 422
W13 GET /trips?limit=51 -> 422
W14 GET /trips/22 -> 200 {'id': 22, 'origin': 'Pune', 'destination': 'Mumbai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Seater', 'fare_inr': 280, 'seats_left': 35}
W14 GET /trips/999 -> 404
W15 GET /operator/summary (as aarav) -> 403
W16 GET /operator/summary (as ops.manager) -> 200 revenue_inr=182705 by_status={'cancelled': 18, 'completed': 16, 'confirmed': 62, 'held': 14} busiest='Goa to Mumbai' seats=38
W17 POST /operator/release-stale-holds (as ops.manager) -> 200 released=12 booking_ids=[8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107]
W17 POST /operator/release-stale-holds (as ops.manager) -> 200 released=0 booking_ids=[]
W18 GET /operator/summary (as ops.manager) -> 200 revenue_inr=182705 by_status={'cancelled': 30, 'completed': 16, 'confirmed': 62, 'held': 2} busiest='Goa to Mumbai' seats=34
W19 POST /bookings (as aarav) -> 201 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"held","created_at":"2026-12-01 09:00:00"}
W19 notifications.log: booking 111: 3 seat(s) held on trip 22
W19 GET /trips/22 seats_left = 32
W20 POST /bookings (as aarav) -> 422 seats 0
W20 POST /bookings (as aarav) -> 422 seats 7
W20 POST /bookings (as aarav) -> 404 trip 999
W20 POST /bookings (as aarav) -> 400 departed trip 1
W20 POST /bookings (as ops.manager) -> 403 as operator
W20 POST /bookings -> 401 no token
W21 POST /bookings (as aarav) -> 201 id=112 amount_inr=8940
W21 POST /bookings (as aarav) -> 201 id=113 amount_inr=8940
W21 POST /bookings (as aarav) -> 201 id=114 amount_inr=8940
W21 POST /bookings (as aarav) -> 201 id=115 amount_inr=8940
W21 GET /trips/15 seats_left = 0
W21 POST /bookings (as aarav) -> 400 {"detail":"Not enough seats: 0 seats left"}
W22 POST /bookings/111/pay (as diya) -> 403
W22 POST /bookings/111/pay (as aarav) -> 200 status=confirmed
W22 POST /bookings/111/pay (as aarav) -> 400
W23 GET /operator/summary (as ops.manager) -> 200 revenue_inr=183545 by_status={'cancelled': 30, 'completed': 16, 'confirmed': 63, 'held': 6} busiest='Bengaluru to Hyderabad' seats=47
W24 PATCH /bookings/111/status (as aarav) -> 403 requested=boarded
W24 PATCH /bookings/111/status (as conductor.one) -> 400 requested=completed
W24 PATCH /bookings/111/status (as conductor.one) -> 422 requested=held
W24 PATCH /bookings/111/status (as conductor.one) -> 200 requested=boarded
W24 PATCH /bookings/111/status (as conductor.one) -> 400 requested=boarded
W24 PATCH /bookings/111/status (as conductor.one) -> 200 requested=completed
W24 POST /bookings/111/cancel (as aarav) -> 400
W25 POST /bookings/3/cancel (as dev) -> 200 {"id":3,"status":"cancelled","refund_inr":740}
W25 POST /bookings/18/cancel (as ishaan) -> 200 {"id":18,"status":"cancelled","refund_inr":2034}
W25 POST /bookings/1/cancel (as rohan) -> 200 {"id":1,"status":"cancelled","refund_inr":0}
W25 POST /bookings/1/cancel (as rohan) -> 400 {"detail":"This booking cannot be cancelled"}
W25 POST /bookings/6/cancel (as kabir) -> 200 {"id":6,"status":"cancelled","refund_inr":0}
W25 POST /bookings/2/cancel (as rohan) -> 403 {"detail":"This is not your booking"}
W26 GET /bookings?status=held (as ops.manager) -> 200 total=5 page=1 limit=10 ids=[38, 112, 113, 114, 115]
W27 GET /bookings (as aarav) -> 200 total=15 page=1 limit=10 ids=[22, 27, 28, 35, 41, 62, 72, 82, 91, 106]
W27 GET /bookings (as conductor.one) -> 403
W27 GET /bookings (as ops.manager) -> 200 total=115
W28 GET /operator/summary (as ops.manager) -> 200 revenue_inr=180771 by_status={'cancelled': 34, 'completed': 17, 'confirmed': 59, 'held': 5} busiest='Bengaluru to Hyderabad' seats=45

== Part C checkpoints ==
merge_sorted: [360, 375, 540, 540, 900, 1320]
second_highest_fare(seed fares): 1500
duplicate_bookings(seed bookings): [(6, 15), (15, 48), (18, 47), (20, 43)]
budget 1000: pairs=[(0, 25), (2, 24), (23, 42), (27, 42)] nested_comparisons=1225 hashed_lookups=50
budget 1500: pairs=[(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)] nested_comparisons=1225 hashed_lookups=50
C2 GET /routes/1/timetable?operator_a=Coastline%20Express&operator_b=Highway%20Kings -> 200 [(2, 'Highway Kings', '2026-12-01 18:00:00'), (3, 'Coastline Express', '2026-12-02 06:15:00'), (4, 'Highway Kings', '2026-12-02 21:45:00'), (5, 'Coastline Express', '2026-12-03 10:00:00')]
C2 GET /routes/1/timetable?operator_a=Highway%20Kings&operator_b=Nobody -> 200 trip_ids=[2, 4]
C2 GET /routes/999/timetable?operator_a=a&operator_b=b -> 404
C3 POST /ai/search 'Pune to Goa under 800' -> 200 parsed={'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None} total=2 ids=[42, 43]
C3 POST /ai/search 'I need an AC sleeper from Mumbai to Goa below INR 1,200' -> 200 parsed={'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'} total=0 ids=[]
C3 POST /ai/search 'non ac bus Hyderabad to Pune' -> 200 parsed={'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'} total=2 ids=[47, 48]
C3 POST /ai/search 'anything leaving Chennai' -> 200 parsed={'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None} total=4 ids=[7, 8, 9, 10]
C3 POST /ai/search 'cheap bus to Bengaluru within 600 rupees' -> 200 parsed={'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None} total=3 ids=[8, 9, 10]
C3 POST /ai/search 'hello there' -> 502
C3 POST /ai/search 'Delhi to Jaipur under 500' -> 502
C4 GET /advisories/search q='refund for cancelling a ticket' -> 200 [(1, 'Cancellation and refund policy', 0.4042), (3, 'Boarding time', 0.3397), (8, 'Delayed departure', 0.2981)]
C4 GET /advisories/search q='luggage kg allowance' -> 200 [(2, 'Luggage allowance', 0.6236), (6, 'Rest stops', 0.2722), (3, 'Boarding time', 0.2265)]
C4 GET /advisories/search q='pay seat hold within minutes' -> 200 [(5, 'Seat hold timer', 0.6025), (7, 'Child fares', 0.2683), (3, 'Boarding time', 0.2631)]
C4 GET /advisories/search q='child ticket' -> 200 [(7, 'Child fares', 0.4243), (3, 'Boarding time', 0.2774), (8, 'Delayed departure', 0.1826)]
C4 GET /advisories/search?q=ab -> 422
```

### Automated check run (python verify.py), including CORS, token and password evidence

A token whose payload or signature was altered is rejected with 401 (the lines `tampered payload` and `tampered signature` below). The CORS preflight for the allowed origin returns the matching header; the same preflight from an unknown origin returns none (the server answers it with 400). Registering with an 80-character password returns 422 and logging in with one returns 401, never a 500. After W28 the ledger holds 105 rows, 14 of them refunds.

```
PASS W01 health
PASS W02 wrong password -> 401
PASS W03 me
PASS W04 me without token -> 401
PASS W05 register -> 201
PASS W06 register again -> 400
PASS W07 short password -> 422
PASS W08 trips list
PASS W09 Pune to Goa
PASS W10 max_fare 600
PASS W11 case-insensitive filters
PASS W12 paging
PASS W13 max_fare=0 -> 422
PASS W13 limit=51 -> 422
PASS W14 trip 22
PASS W14 trip 999 -> 404
PASS W15 summary as passenger -> 403
PASS W16 summary
PASS W17 release stale holds
PASS W17 release again -> 0
PASS W18 summary after release
PASS W19 create booking
PASS W19 notifications.log line
PASS W19 seats_left 32
PASS W20 seats 0 -> 422
PASS W20 seats 7 -> 422
PASS W20 trip 999 -> 404
PASS W20 departed trip -> 400
PASS W20 operator -> 403
PASS W20 no token -> 401
PASS W21 four bookings of 6 seats
PASS W21 trip 15 seats_left 0
PASS W21 sold out -> 400, message says 0
PASS W22 pay as non-owner -> 403
PASS W22 pay as owner -> confirmed
PASS W22 pay again -> 400
PASS W23 summary
PASS W24 passenger patch -> 403
PASS W24 confirmed -> completed -> 400
PASS W24 status held -> 422
PASS W24 boarded -> 200
PASS W24 boarded again -> 400
PASS W24 completed -> 200
PASS W24 cancel completed -> 400
PASS W25 booking 3 refund 740
PASS W25 booking 18 refund 2034
PASS W25 booking 1 refund 0
PASS W25 cancel again -> 400
PASS W25 held booking 6 refund 0
PASS W25 not the owner -> 403
PASS W26 held bookings
PASS W27 aarav bookings
PASS W27 conductor -> 403
PASS W27 operator total 115
PASS W28 summary
PASS CORS allowed origin gets the header
     preflight localhost:5500 -> 200 access-control-allow-origin: http://localhost:5500
PASS CORS unknown origin gets no header
     preflight evil.test -> 400 access-control-allow-origin: None
PASS tampered payload -> 401
PASS tampered signature -> 401
PASS ledger has 105 rows, 14 refunds
PASS register with 80-char password -> 422
PASS login with 80-char password -> 401
PASS C1 merge_sorted numbers
PASS C1 merge_sorted empty
PASS C1 merge_sorted ties, a first
PASS C1 second_highest
PASS C1 second_highest none
PASS C1 duplicate_bookings small
PASS C1 second_highest on seed fares is 1500
PASS C1 duplicates on seed bookings
PASS C1 budget 1000 nested
PASS C1 budget 1000 hashed
PASS C1 budget 1500 nested
PASS C1 budget 1500 hashed
PASS C2 route 1 merged
PASS C2 swapped parameters give the same list
PASS C2 unknown operator
PASS C2 route 999 -> 404
PASS C2 missing parameter -> 422
PASS C3 'Pune to Goa under 800'
PASS C3 'I need an AC sleeper from Mumbai to Goa below INR 1,200'
PASS C3 'non ac bus Hyderabad to Pune'
PASS C3 'anything leaving Chennai'
PASS C3 'cheap bus to Bengaluru within 600 rupees'
PASS C3 'hello there' -> 502
PASS C3 'Delhi to Jaipur under 500' -> 502
PASS C3 invalid body -> 422
PASS C4 cosine_similarity([1, 0], [1, 0])
PASS C4 cosine_similarity([1, 0], [0, 1])
PASS C4 cosine_similarity([0, 0], [1, 1])
PASS C4 cosine_similarity([1, 2, 3], [2, 4, 6])
PASS C4 cosine_similarity([1, 1, 0], [1, 0, 1])
PASS C4 'refund for cancelling a ticket'
PASS C4 'luggage kg allowance'
PASS C4 'pay seat hold within minutes'
PASS C4 'child ticket'
PASS C4 q too short -> 422
PASS C4 top_k 9 -> 422

DONE: all checks passed
```

### Part D: browser steps F1 to F10

Run with the API on port 8000, the client served on port 5500 and a freshly loaded database.

| Step | Action | Observed |
|---|---|---|
| F1 | open the page | 10 cards; message `40 trips found` |
| F2 | origin Pune, destination Goa, submit | 4 cards; message `4 trips found`; request made `http://127.0.0.1:8000/trips?origin=Pune&destination=Goa`; first card title `Pune to Goa` |
| F3 | max fare `abc`, then `0`, submit | message `Max fare must be a positive whole number` both times; no request sent |
| F4 | clear origin and destination, max fare 600, submit | message `12 trips found`; 10 cards |
| F5 | origin Delhi, others empty, submit | no cards; one element with class `empty` reading `No trips found` |
| F6 | search Pune to Goa, click a book button while signed out | message `Please log in first`; no request sent |
| F7 | sign in as diya@mail.test with a wrong password | message `Wrong email or password`; nothing stored under `seatdesk_token` |
| F8 | sign in as diya@mail.test with SeatDesk@2026 | message `Logged in as diya@mail.test`; a three-part token (two dots) stored under `seatdesk_token` |
| F9 | click the book button of the first Pune to Goa card (trip 42) | after the reload, message `Seat held: booking #111, INR 620` |
| F10 | look at that card again | seats left went from 41 to 40 |