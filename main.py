"""SeatDesk API application. Run with: uvicorn main:app --port 8000"""
import logging
import time

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
import schemas
from db import get_db
from security import create_token, get_current_user, hash_password, verify_password
from seed_data import DESK_NOW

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


# ---------- endpoints ----------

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