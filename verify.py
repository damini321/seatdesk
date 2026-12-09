"""Run the brief's walkthrough checkpoints against a freshly loaded database.
Usage: python verify.py"""
import os
import warnings

warnings.filterwarnings("ignore")

import load_seed

load_seed.load()                      # fresh database, so the checks always start the same
if os.path.exists("notifications.log"):
    os.remove("notifications.log")

from fastapi.testclient import TestClient

from main import app

import logging
logging.disable(logging.INFO)

client = TestClient(app)
failures = 0


def check(name, ok, got=None):
    global failures
    if not ok:
        failures += 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got: {got}"))


def login(email, password="SeatDesk@2026"):
    return client.post("/auth/login", json={"email": email, "password": password})


def auth(email):
    return {"Authorization": "Bearer " + login(email).json()["access_token"]}


def ids(response):
    return [t["id"] for t in response.json()["items"]]


# ---- W01 to W07: health and sign-in ----
r = client.get("/health")
check("W01 health", r.status_code == 200 and r.json() == {"status": "ok"}, r.text)

r = login("aarav@mail.test", "wrong")
check("W02 wrong password -> 401", r.status_code == 401 and r.json()["detail"] == "Wrong email or password", r.text)

r = client.get("/auth/me", headers=auth("aarav@mail.test"))
check("W03 me", r.status_code == 200 and r.json() == {
    "id": 5, "email": "aarav@mail.test", "full_name": "Aarav Rao", "role": "passenger"}, r.text)

r = client.get("/auth/me")
check("W04 me without token -> 401", r.status_code == 401, r.status_code)

body = {"email": "new.user@mail.test", "password": "Passw0rd!", "full_name": "New User"}
r = client.post("/auth/register", json=body)
check("W05 register -> 201", r.status_code == 201 and "access_token" in r.json(), r.text)

r = client.post("/auth/register", json=body)
check("W06 register again -> 400", r.status_code == 400, r.status_code)

r = client.post("/auth/register", json={**body, "email": "x@mail.test", "password": "short"})
check("W07 short password -> 422", r.status_code == 422, r.status_code)

# ---- W08 to W14: trips ----
r = client.get("/trips")
j = r.json()
first = j["items"][0]
check("W08 trips list", r.status_code == 200 and j["total"] == 40 and j["page"] == 1 and j["limit"] == 10
      and ids(r) == [2, 3, 4, 5, 7, 8, 9, 10, 12, 13] and "x-process-time" in r.headers
      and first == {"id": 2, "origin": "Bengaluru", "destination": "Chennai", "operator": "Highway Kings",
                    "departure_at": "2026-12-01 18:00:00", "bus_type": "AC Sleeper",
                    "fare_inr": 920, "seats_left": 26}, r.text[:300])

r = client.get("/trips?origin=Pune&destination=Goa")
check("W09 Pune to Goa", r.json()["total"] == 4 and ids(r) == [42, 43, 44, 45], r.text[:200])

r = client.get("/trips?max_fare=600")
check("W10 max_fare 600", r.json()["total"] == 12 and ids(r) == [5, 8, 9, 10, 22, 23, 24, 25, 27, 28], r.text[:200])

r = client.get("/trips?origin=pune&destination=goa&max_fare=800")
check("W11 case-insensitive filters", r.json()["total"] == 2 and ids(r) == [42, 43], r.text[:200])

r = client.get("/trips?page=2&limit=15")
j = r.json()
check("W12 paging", j["total"] == 40 and j["page"] == 2 and j["limit"] == 15 and ids(r) == [
    20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38], r.text[:200])

check("W13 max_fare=0 -> 422", client.get("/trips?max_fare=0").status_code == 422)
check("W13 limit=51 -> 422", client.get("/trips?limit=51").status_code == 422)

r = client.get("/trips/22")
j = r.json()
check("W14 trip 22", r.status_code == 200 and j["origin"] == "Pune" and j["destination"] == "Mumbai"
      and j["departure_at"] == "2026-12-01 18:00:00" and j["bus_type"] == "AC Seater"
      and j["fare_inr"] == 280 and j["seats_left"] == 35, r.text)
check("W14 trip 999 -> 404", client.get("/trips/999").status_code == 404)


# ---- W15 to W18: operator desk ----
def summary(email="ops.manager@seatdesk.test"):
    return client.get("/operator/summary", headers=auth(email))


check("W15 summary as passenger -> 403", summary("aarav@mail.test").status_code == 403)

j = summary().json()
check("W16 summary", j["revenue_inr"] == 182705 and j["bookings_by_status"] == {
    "confirmed": 62, "cancelled": 18, "held": 14, "completed": 16}
    and j["busiest_route"] == "Goa to Mumbai" and j["busiest_route_seats"] == 38, j)

ops = auth("ops.manager@seatdesk.test")
r = client.post("/operator/release-stale-holds", headers=ops)
check("W17 release stale holds", r.json() == {"released": 12, "booking_ids": [
    8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107]}, r.text)
r = client.post("/operator/release-stale-holds", headers=ops)
check("W17 release again -> 0", r.json()["released"] == 0, r.text)

j = summary().json()
check("W18 summary after release", j["revenue_inr"] == 182705 and j["bookings_by_status"] == {
    "confirmed": 62, "cancelled": 30, "held": 2, "completed": 16}
    and j["busiest_route"] == "Goa to Mumbai" and j["busiest_route_seats"] == 34, j)

# ---- W19 to W21: creating bookings ----
aarav = auth("aarav@mail.test")
r = client.post("/bookings", json={"trip_id": 22, "seats": 3}, headers=aarav)
check("W19 create booking", r.status_code == 201 and r.json() == {
    "id": 111, "trip_id": 22, "passenger_id": 5, "seats": 3, "amount_inr": 840,
    "status": "held", "created_at": "2026-12-01 09:00:00"}, r.text)
with open("notifications.log", encoding="utf-8") as f:
    check("W19 notifications.log line", any(line.startswith("booking 111:") for line in f))
check("W19 seats_left 32", client.get("/trips/22").json()["seats_left"] == 32)

check("W20 seats 0 -> 422", client.post("/bookings", json={"trip_id": 22, "seats": 0}, headers=aarav).status_code == 422)
check("W20 seats 7 -> 422", client.post("/bookings", json={"trip_id": 22, "seats": 7}, headers=aarav).status_code == 422)
check("W20 trip 999 -> 404", client.post("/bookings", json={"trip_id": 999, "seats": 1}, headers=aarav).status_code == 404)
check("W20 departed trip -> 400", client.post("/bookings", json={"trip_id": 1, "seats": 1}, headers=aarav).status_code == 400)
check("W20 operator -> 403", client.post("/bookings", json={"trip_id": 22, "seats": 1}, headers=ops).status_code == 403)
check("W20 no token -> 401", client.post("/bookings", json={"trip_id": 22, "seats": 1}).status_code == 401)

new_ids = []
for _ in range(4):
    r = client.post("/bookings", json={"trip_id": 15, "seats": 6}, headers=aarav)
    new_ids.append((r.status_code, r.json().get("id"), r.json().get("amount_inr")))
check("W21 four bookings of 6 seats", new_ids == [(201, 112, 8940), (201, 113, 8940), (201, 114, 8940), (201, 115, 8940)], new_ids)
check("W21 trip 15 seats_left 0", client.get("/trips/15").json()["seats_left"] == 0)
r = client.post("/bookings", json={"trip_id": 15, "seats": 1}, headers=aarav)
check("W21 sold out -> 400, message says 0", r.status_code == 400 and "0 seats" in r.json()["detail"], r.text)

# ---- W22 to W23: payment ----
diya = auth("diya@mail.test")
check("W22 pay as non-owner -> 403", client.post("/bookings/111/pay", headers=diya).status_code == 403)
r = client.post("/bookings/111/pay", headers=aarav)
check("W22 pay as owner -> confirmed", r.status_code == 200 and r.json()["status"] == "confirmed", r.text)
check("W22 pay again -> 400", client.post("/bookings/111/pay", headers=aarav).status_code == 400)

j = summary().json()
check("W23 summary", j["revenue_inr"] == 183545 and j["bookings_by_status"] == {
    "confirmed": 63, "cancelled": 30, "held": 6, "completed": 16}
    and j["busiest_route"] == "Bengaluru to Hyderabad" and j["busiest_route_seats"] == 47, j)


# ---- W24: lifecycle ----
cond = auth("conductor.one@seatdesk.test")
patch = lambda who, s: client.patch("/bookings/111/status", json={"status": s}, headers=who)
check("W24 passenger patch -> 403", patch(aarav, "boarded").status_code == 403)
check("W24 confirmed -> completed -> 400", patch(cond, "completed").status_code == 400)
check("W24 status held -> 422", patch(cond, "held").status_code == 422)
r = patch(cond, "boarded")
check("W24 boarded -> 200", r.status_code == 200 and r.json()["status"] == "boarded", r.text)
check("W24 boarded again -> 400", patch(cond, "boarded").status_code == 400)
r = patch(cond, "completed")
check("W24 completed -> 200", r.status_code == 200 and r.json()["status"] == "completed", r.text)
check("W24 cancel completed -> 400", client.post("/bookings/111/cancel", headers=aarav).status_code == 400)

# ---- W25 to W28: cancellation, refunds and listings ----
cancel = lambda who, bid: client.post(f"/bookings/{bid}/cancel", headers=who)
r = cancel(auth("dev@mail.test"), 3)
check("W25 booking 3 refund 740", r.status_code == 200 and r.json()["refund_inr"] == 740, r.text)
r = cancel(auth("ishaan@mail.test"), 18)
check("W25 booking 18 refund 2034", r.status_code == 200 and r.json()["refund_inr"] == 2034, r.text)
rohan = auth("rohan@mail.test")
r = cancel(rohan, 1)
check("W25 booking 1 refund 0", r.status_code == 200 and r.json()["refund_inr"] == 0, r.text)
check("W25 cancel again -> 400", cancel(rohan, 1).status_code == 400)
r = cancel(auth("kabir@mail.test"), 6)
check("W25 held booking 6 refund 0", r.status_code == 200 and r.json()["refund_inr"] == 0, r.text)
check("W25 not the owner -> 403", cancel(rohan, 2).status_code == 403)

r = client.get("/bookings?status=held", headers=ops)
check("W26 held bookings", r.json()["total"] == 5 and [b["id"] for b in r.json()["items"]] == [
    38, 112, 113, 114, 115], r.text[:200])

r = client.get("/bookings", headers=aarav)
check("W27 aarav bookings", r.json()["total"] == 15 and [b["id"] for b in r.json()["items"]] == [
    22, 27, 28, 35, 41, 62, 72, 82, 91, 106], r.text[:200])
check("W27 conductor -> 403", client.get("/bookings", headers=cond).status_code == 403)
check("W27 operator total 115", client.get("/bookings", headers=ops).json()["total"] == 115)

j = summary().json()
check("W28 summary", j["revenue_inr"] == 180771 and j["bookings_by_status"] == {
    "confirmed": 59, "cancelled": 34, "completed": 17, "held": 5}
    and j["busiest_route"] == "Bengaluru to Hyderabad" and j["busiest_route_seats"] == 45, j)

# ---- Extra Part B checks: CORS, tampered tokens, ledger, long passwords ----
pre = client.options("/bookings", headers={
    "Origin": "http://localhost:5500", "Access-Control-Request-Method": "POST"})
check("CORS allowed origin gets the header",
      pre.headers.get("access-control-allow-origin") == "http://localhost:5500", dict(pre.headers))
print("     preflight localhost:5500 ->", pre.status_code,
      "access-control-allow-origin:", pre.headers.get("access-control-allow-origin"))

evil = client.options("/bookings", headers={
    "Origin": "http://evil.test", "Access-Control-Request-Method": "POST"})
check("CORS unknown origin gets no header",
      "access-control-allow-origin" not in evil.headers, dict(evil.headers))
print("     preflight evil.test ->", evil.status_code,
      "access-control-allow-origin:", evil.headers.get("access-control-allow-origin"))

token = login("aarav@mail.test").json()["access_token"]
head, payload, sig = token.split(".")
bad_payload = head + "." + payload[:-2] + ("AA" if payload[-2:] != "AA" else "BB") + "." + sig
bad_sig = head + "." + payload + "." + sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")
r1 = client.get("/auth/me", headers={"Authorization": "Bearer " + bad_payload})
r2 = client.get("/auth/me", headers={"Authorization": "Bearer " + bad_sig})
check("tampered payload -> 401", r1.status_code == 401, r1.status_code)
check("tampered signature -> 401", r2.status_code == 401, r2.status_code)

import sqlite3
con = sqlite3.connect("seatdesk.db")
total, refunds = con.execute("select count(*), sum(entry_type='refund') from ledger").fetchone()
con.close()
check("ledger has 105 rows, 14 refunds", (total, refunds) == (105, 14), (total, refunds))

long_pw = "a" * 80
r = client.post("/auth/register", json={"email": "long@mail.test", "password": long_pw, "full_name": "Long"})
check("register with 80-char password -> 422", r.status_code == 422, r.status_code)
r = login("aarav@mail.test", long_pw)
check("login with 80-char password -> 401", r.status_code == 401, r.status_code)

# ---- Part C1: algorithms toolkit ----
from algo import (duplicate_bookings, merge_sorted, pairs_for_budget_hashed,
                  pairs_for_budget_nested, second_highest_fare)
from seed_data import build

check("C1 merge_sorted numbers", merge_sorted([360, 540, 1320], [375, 540, 900]) == [360, 375, 540, 540, 900, 1320])
check("C1 merge_sorted empty", merge_sorted([], [5]) == [5])
check("C1 merge_sorted ties, a first", merge_sorted([(1, 'a'), (2, 'a')], [(1, 'b'), (2, 'b')],
      key=lambda t: t[0]) == [(1, 'a'), (1, 'b'), (2, 'a'), (2, 'b')])
check("C1 second_highest", second_highest_fare([920, 700, 920, 690, 700]) == 700)
check("C1 second_highest none", second_highest_fare([500, 500]) is None and second_highest_fare([]) is None)
check("C1 duplicate_bookings small", duplicate_bookings([
    {"passenger_id": 1, "trip_id": 2}, {"passenger_id": 1, "trip_id": 2},
    {"passenger_id": 1, "trip_id": 2}, {"passenger_id": 3, "trip_id": 2}]) == [(1, 2)])

data = build()
fares = [t["fare_inr"] for t in data["trips"]]
check("C1 second_highest on seed fares is 1500", second_highest_fare(fares) == 1500)
check("C1 duplicates on seed bookings", duplicate_bookings(data["bookings"]) == [(6, 15), (15, 48), (18, 47), (20, 43)])

p1000 = [(0, 25), (2, 24), (23, 42), (27, 42)]
p1500 = [(0, 34), (2, 33), (17, 29), (20, 30), (20, 43), (25, 40), (35, 45), (35, 47), (42, 44), (45, 46), (46, 47)]
for budget, expected in ((1000, p1000), (1500, p1500)):
    nested = pairs_for_budget_nested(fares, budget)
    hashed = pairs_for_budget_hashed(fares, budget)
    check(f"C1 budget {budget} nested", nested == (expected, 1225), nested)
    check(f"C1 budget {budget} hashed", hashed == (expected, 50), hashed)

# ---- Part C2: combined timetable ----
url = "/routes/1/timetable?operator_a=Coastline Express&operator_b=Highway Kings"
r = client.get(url)
check("C2 route 1 merged", r.status_code == 200 and [x["trip_id"] for x in r.json()] == [2, 3, 4, 5]
      and [x["operator"] for x in r.json()] == ["Highway Kings", "Coastline Express", "Highway Kings", "Coastline Express"]
      and [x["departure_at"] for x in r.json()] == ["2026-12-01 18:00:00", "2026-12-02 06:15:00",
                                                    "2026-12-02 21:45:00", "2026-12-03 10:00:00"], r.text)
swapped = client.get("/routes/1/timetable?operator_a=Highway Kings&operator_b=Coastline Express")
check("C2 swapped parameters give the same list", swapped.json() == r.json(), swapped.text)
r = client.get("/routes/1/timetable?operator_a=Highway Kings&operator_b=Nobody")
check("C2 unknown operator", r.status_code == 200 and [x["trip_id"] for x in r.json()] == [2, 4], r.text)
check("C2 route 999 -> 404", client.get("/routes/999/timetable?operator_a=a&operator_b=b").status_code == 404)
check("C2 missing parameter -> 422", client.get("/routes/1/timetable?operator_a=Highway Kings").status_code == 422)

# ---- Part C3: free-text trip search ----
ai_cases = [
    ("Pune to Goa under 800",
     {"origin": "Pune", "destination": "Goa", "max_fare_inr": 800, "bus_type": None}, 2, [42, 43]),
    ("I need an AC sleeper from Mumbai to Goa below INR 1,200",
     {"origin": "Mumbai", "destination": "Goa", "max_fare_inr": 1200, "bus_type": "AC Sleeper"}, 0, []),
    ("non ac bus Hyderabad to Pune",
     {"origin": "Hyderabad", "destination": "Pune", "max_fare_inr": None, "bus_type": "Non-AC Seater"}, 2, [47, 48]),
    ("anything leaving Chennai",
     {"origin": "Chennai", "destination": None, "max_fare_inr": None, "bus_type": None}, 4, [7, 8, 9, 10]),
    ("cheap bus to Bengaluru within 600 rupees",
     {"origin": None, "destination": "Bengaluru", "max_fare_inr": 600, "bus_type": None}, 3, [8, 9, 10]),
]
for text, parsed, total, trip_ids in ai_cases:
    r = client.post("/ai/search", json={"query": text})
    j = r.json()
    check(f"C3 '{text}'", r.status_code == 200 and j["parsed"] == parsed and j["total"] == total
          and [t["id"] for t in j["trips"]] == trip_ids, r.text[:300])

check("C3 'hello there' -> 502", client.post("/ai/search", json={"query": "hello there"}).status_code == 502)
check("C3 'Delhi to Jaipur under 500' -> 502",
      client.post("/ai/search", json={"query": "Delhi to Jaipur under 500"}).status_code == 502)
check("C3 invalid body -> 422", client.post("/ai/search", json={}).status_code == 422)

# ---- Part C4: policy search ----
import math
from algo import cosine_similarity

for a, b, expected in (([1, 0], [1, 0], 1.0), ([1, 0], [0, 1], 0.0), ([0, 0], [1, 1], 0.0),
                       ([1, 2, 3], [2, 4, 6], 1.0), ([1, 1, 0], [1, 0, 1], 0.5)):
    got = cosine_similarity(a, b)
    check(f"C4 cosine_similarity({a}, {b})", math.isclose(got, expected, abs_tol=1e-9), got)

advisory_cases = [
    ("refund for cancelling a ticket", [(1, 0.4042), (3, 0.3397), (8, 0.2981)]),
    ("luggage kg allowance", [(2, 0.6236), (6, 0.2722), (3, 0.2265)]),
    ("pay seat hold within minutes", [(5, 0.6025), (7, 0.2683), (3, 0.2631)]),
    ("child ticket", [(7, 0.4243), (3, 0.2774), (8, 0.1826)]),
]
for q, expected in advisory_cases:
    r = client.get("/advisories/search", params={"q": q, "top_k": 3})
    j = r.json()
    ok = (r.status_code == 200 and [h["id"] for h in j] == [e[0] for e in expected]
          and all(abs(h["score"] - e[1]) <= 0.0005 for h, e in zip(j, expected)))
    check(f"C4 '{q}'", ok, r.text[:300])

check("C4 q too short -> 422", client.get("/advisories/search?q=ab").status_code == 422)
check("C4 top_k 9 -> 422", client.get("/advisories/search?q=refund&top_k=9").status_code == 422)

print("\nDONE:", "all checks passed" if failures == 0 else f"{failures} check(s) failed")