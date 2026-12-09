"""SeatDesk API application. Run with: uvicorn main:app --port 8000"""
import logging
import time
from datetime import datetime, timedelta

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
import schemas
from db import get_db
from security import create_token, get_current_user, hash_password, require_roles, verify_password
from seed_data import DESK_NOW, FMT
from advisories import ADVISORIES
from algo import cosine_similarity, merge_sorted
from mock_llm import mock_embed
from llm_client import LLMError, extract_trip_query

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seatdesk")

app = FastAPI(title="SeatDesk API")

# CORS: allow exactly one browser origin (the Part D client).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Statuses whose seats are still taken (a cancelled booking frees its seats).
SEAT_HOLDING = ("held", "confirmed", "boarded", "completed")

# A held booking created before this moment is more than 15 minutes old at the desk clock.
STALE_CUTOFF = (datetime.strptime(DESK_NOW, FMT) - timedelta(minutes=15)).strftime(FMT)


@app.middleware("http")
async def time_requests(request: Request, call_next):
    """Measure each request, add X-Process-Time to the response and log one line."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    response.headers["X-Process-Time"] = f"{elapsed:.4f}"
    logger.info("%s %s -> %s in %.4fs", request.method, request.url.path, response.status_code, elapsed)
    return response


# ---------- helpers for trips ----------

def trip_select():
    """SELECT for trips with route names and seats_left, computed in ONE grouped query."""
    taken = (
        select(models.Booking.trip_id.label("trip_id"), func.sum(models.Booking.seats).label("taken"))
        .where(models.Booking.status.in_(SEAT_HOLDING))
        .group_by(models.Booking.trip_id)
        .subquery()
    )
    seats_left = (models.Trip.total_seats - func.coalesce(taken.c.taken, 0)).label("seats_left")
    return (
        select(models.Trip, models.Route.origin, models.Route.destination, seats_left)
        .join(models.Route, models.Trip.route_id == models.Route.id)
        .outerjoin(taken, taken.c.trip_id == models.Trip.id)
    )


def filter_trips(stmt, origin=None, destination=None, bus_type=None, max_fare=None):
    """Future trips only (desk clock), plus the optional filters. Reused by Part C."""
    stmt = stmt.where(models.Trip.departure_at >= DESK_NOW)
    if origin:
        stmt = stmt.where(func.lower(models.Route.origin) == origin.lower())
    if destination:
        stmt = stmt.where(func.lower(models.Route.destination) == destination.lower())
    if bus_type:
        stmt = stmt.where(func.lower(models.Trip.bus_type) == bus_type.lower())
    if max_fare is not None:
        stmt = stmt.where(models.Trip.fare_inr <= max_fare)
    return stmt


def row_to_item(row) -> dict:
    trip, origin, destination, seats_left = row
    return {
        "id": trip.id,
        "origin": origin,
        "destination": destination,
        "operator": trip.operator,
        "departure_at": trip.departure_at,
        "bus_type": trip.bus_type,
        "fare_inr": trip.fare_inr,
        "seats_left": seats_left,
    }


# ---------- endpoints: health and auth ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/register", response_model=schemas.TokenResponse, status_code=201)
def register(body: schemas.RegisterRequest, db: Session = Depends(get_db)):
    existing = db.scalar(select(models.User).where(models.User.email == body.email))
    if existing is not None:
        raise HTTPException(status_code=400, detail="Email already registered")
    # The request has no role field: a new user is always a passenger.
    user = models.User(
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        role="passenger",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return schemas.TokenResponse(access_token=create_token(user))


@app.post("/auth/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == body.email))
    # Same message for an unknown email and a wrong password.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return schemas.TokenResponse(access_token=create_token(user))


@app.get("/auth/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(get_current_user)):
    return user


# ---------- endpoints: trips ----------

@app.get("/trips", response_model=schemas.TripPage)
def list_trips(
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = Query(None, gt=0),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    stmt = filter_trips(trip_select(), origin, destination, bus_type, max_fare)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(models.Trip.id).offset((page - 1) * limit).limit(limit)).all()
    return {"items": [row_to_item(r) for r in rows], "total": total, "page": page, "limit": limit}


@app.get("/trips/{trip_id}", response_model=schemas.TripOut)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    row = db.execute(trip_select().where(models.Trip.id == trip_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return row_to_item(row)


# ---------- endpoints: operator desk ----------

@app.get("/operator/summary", response_model=schemas.OperatorSummary)
def operator_summary(
    user: models.User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    charges = db.scalar(select(func.coalesce(func.sum(models.Ledger.amount_inr), 0))
                        .where(models.Ledger.entry_type == "charge"))
    refunds = db.scalar(select(func.coalesce(func.sum(models.Ledger.amount_inr), 0))
                        .where(models.Ledger.entry_type == "refund"))
    by_status = dict(db.execute(
        select(models.Booking.status, func.count()).group_by(models.Booking.status)).all())
    busiest = db.execute(
        select(models.Route.origin, models.Route.destination, func.sum(models.Booking.seats).label("s"))
        .join(models.Trip, models.Trip.route_id == models.Route.id)
        .join(models.Booking, models.Booking.trip_id == models.Trip.id)
        .where(models.Booking.status != "cancelled")
        .group_by(models.Route.id, models.Route.origin, models.Route.destination)
        .order_by(func.sum(models.Booking.seats).desc(), models.Route.id.asc())
    ).first()
    return {
        "revenue_inr": charges - refunds,
        "bookings_by_status": by_status,
        "busiest_route": f"{busiest[0]} to {busiest[1]}" if busiest else None,
        "busiest_route_seats": busiest[2] if busiest else 0,
    }


@app.post("/operator/release-stale-holds", response_model=schemas.ReleaseOut)
def release_stale_holds(
    user: models.User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    stale = db.scalars(
        select(models.Booking)
        .where(models.Booking.status == "held", models.Booking.created_at < STALE_CUTOFF)
        .order_by(models.Booking.id)
    ).all()
    for booking in stale:
        booking.status = "cancelled"                  # no ledger row: it was never charged
    db.commit()
    return {"released": len(stale), "booking_ids": [b.id for b in stale]}


# ---------- helpers for bookings ----------

def write_notification(booking_id: int, trip_id: int, seats: int):
    """Runs AFTER the response is sent (background task)."""
    with open("notifications.log", "a", encoding="utf-8") as f:
        f.write(f"booking {booking_id}: {seats} seat(s) held on trip {trip_id}\n")


def get_booking_or_404(db: Session, booking_id: int) -> models.Booking:
    booking = db.get(models.Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


def get_own_booking(db: Session, booking_id: int, user: models.User) -> models.Booking:
    booking = get_booking_or_404(db, booking_id)
    if booking.passenger_id != user.id:
        raise HTTPException(status_code=403, detail="This is not your booking")
    return booking


# ---------- endpoints: bookings ----------

@app.post("/bookings", response_model=schemas.BookingOut, status_code=201)
def create_booking(
    body: schemas.BookingCreate,
    background_tasks: BackgroundTasks,
    user: models.User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    row = db.execute(trip_select().where(models.Trip.id == body.trip_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    trip, _, _, seats_left = row
    if trip.departure_at < DESK_NOW:
        raise HTTPException(status_code=400, detail="This trip has already departed")
    if body.seats > seats_left:
        raise HTTPException(status_code=400, detail=f"Not enough seats: {seats_left} seats left")
    booking = models.Booking(
        trip_id=trip.id,
        passenger_id=user.id,
        seats=body.seats,
        amount_inr=body.seats * trip.fare_inr,   # the server decides the price
        status="held",
        created_at=DESK_NOW,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    background_tasks.add_task(write_notification, booking.id, trip.id, booking.seats)
    return booking


@app.get("/bookings", response_model=schemas.BookingPage)
def list_bookings(
    status: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    user: models.User = Depends(require_roles("passenger", "operator")),
    db: Session = Depends(get_db),
):
    stmt = select(models.Booking)
    if user.role == "passenger":                      # passengers see only their own
        stmt = stmt.where(models.Booking.passenger_id == user.id)
    if status:
        stmt = stmt.where(models.Booking.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(models.Booking.id).offset((page - 1) * limit).limit(limit)).all()
    return {"items": items, "total": total, "page": page, "limit": limit}


@app.post("/bookings/{booking_id}/pay", response_model=schemas.BookingOut)
def pay_booking(
    booking_id: int,
    user: models.User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    booking = get_own_booking(db, booking_id, user)
    if booking.status != "held":
        raise HTTPException(status_code=400, detail="Only a held booking can be paid")
    booking.status = "confirmed"
    db.add(models.Ledger(booking_id=booking.id, entry_type="charge", amount_inr=booking.amount_inr))
    db.commit()
    db.refresh(booking)
    return booking


# ---------- endpoints: lifecycle and cancellation ----------

# The only two status moves allowed through PATCH.
ALLOWED_MOVES = {("confirmed", "boarded"), ("boarded", "completed")}


def hours_until(departure_at, now):
    """Hours from the desk clock until the bus leaves."""
    return (datetime.strptime(departure_at, FMT) - datetime.strptime(now, FMT)).total_seconds() / 3600


@app.patch("/bookings/{booking_id}/status", response_model=schemas.BookingOut)
def update_status(
    booking_id: int,
    body: schemas.StatusUpdate,
    user: models.User = Depends(require_roles("operator", "conductor")),
    db: Session = Depends(get_db),
):
    booking = get_booking_or_404(db, booking_id)
    if (booking.status, body.status) not in ALLOWED_MOVES:
        raise HTTPException(status_code=400, detail=f"Cannot move from {booking.status} to {body.status}")
    booking.status = body.status
    db.commit()
    db.refresh(booking)
    return booking


@app.post("/bookings/{booking_id}/cancel", response_model=schemas.CancelOut)
def cancel_booking(
    booking_id: int,
    user: models.User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    booking = get_own_booking(db, booking_id, user)
    if booking.status not in ("held", "confirmed"):
        raise HTTPException(status_code=400, detail="This booking cannot be cancelled")
    refund = 0                                        # a held booking was never charged
    if booking.status == "confirmed":
        h = hours_until(booking.trip.departure_at, DESK_NOW)
        pct = 90 if h >= 24 else (50 if h >= 12 else 0)
        refund = booking.amount_inr * pct // 100
        if refund > 0:
            db.add(models.Ledger(booking_id=booking.id, entry_type="refund", amount_inr=refund))
    booking.status = "cancelled"
    db.commit()
    return {"id": booking.id, "status": "cancelled", "refund_inr": refund}


# ---------- endpoint: combined timetable (Part C2) ----------

@app.get("/routes/{route_id}/timetable", response_model=list[schemas.TimetableItem])
def route_timetable(
    route_id: int,
    operator_a: str = Query(...),
    operator_b: str = Query(...),
    db: Session = Depends(get_db),
):
    if db.get(models.Route, route_id) is None:
        raise HTTPException(status_code=404, detail="Route not found")
    trips = db.scalars(
        select(models.Trip)
        .where(models.Trip.route_id == route_id, models.Trip.departure_at >= DESK_NOW)
        .order_by(models.Trip.departure_at, models.Trip.id)
    ).all()
    list_a = [t for t in trips if t.operator == operator_a]   # an unknown operator gives an empty list
    list_b = [t for t in trips if t.operator == operator_b]
    merged = merge_sorted(list_a, list_b, key=lambda t: t.departure_at)
    return [{"trip_id": t.id, "operator": t.operator, "departure_at": t.departure_at} for t in merged]

# ---------- endpoint: free-text trip search (Part C3) ----------

@app.post("/ai/search", response_model=schemas.AISearchOut)
def ai_search(body: schemas.AISearchRequest, db: Session = Depends(get_db)):
    try:
        parsed = extract_trip_query(body.query)
    except LLMError:
        raise HTTPException(status_code=502, detail="Could not understand the request")
    # Same filters as GET /trips: case-insensitive exact match, fare at or below, future trips only.
    stmt = filter_trips(trip_select(), parsed.origin, parsed.destination,
                        parsed.bus_type, parsed.max_fare_inr)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(models.Trip.id).limit(5)).all()    # first 5 matches
    return {"parsed": parsed, "total": total, "trips": [row_to_item(r) for r in rows]}

# ---------- endpoint: policy search (Part C4) ----------

# Each advisory is turned into a vector once, from title + " " + text.
ADVISORY_VECTORS = [(a, mock_embed(a["title"] + " " + a["text"])) for a in ADVISORIES]


@app.get("/advisories/search", response_model=list[schemas.AdvisoryHit])
def search_advisories(
    q: str = Query(..., min_length=3),
    top_k: int = Query(3, ge=1, le=8),
):
    query_vector = mock_embed(q)
    scored = [
        {"id": a["id"], "title": a["title"], "score": round(cosine_similarity(query_vector, vec), 4)}
        for a, vec in ADVISORY_VECTORS
    ]
    scored.sort(key=lambda hit: (-hit["score"], hit["id"]))   # best score first, ties by id
    return scored[:top_k]