"""Load the fixed SeatDesk seed data into the database. Usage: python load_seed.py"""
import bcrypt
from sqlalchemy import func, select

import models
from db import Base, SessionLocal, engine
from seed_data import DEMO_PASSWORD, build


def load():
    """Drop and recreate every table, then insert the seed rows (parents before children)."""
    data = build()

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    # One bcrypt hash is reused for all users: they all share the demo password.
    password_hash = bcrypt.hashpw(DEMO_PASSWORD.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    with SessionLocal() as db:
        db.add_all([models.User(**u, password_hash=password_hash) for u in data["users"]])
        db.flush()
        db.add_all([models.Route(**r) for r in data["routes"]])
        db.flush()
        db.add_all([models.Trip(**t) for t in data["trips"]])
        db.flush()
        db.add_all([models.Booking(**b) for b in data["bookings"]])
        db.flush()
        db.add_all([models.Ledger(**e) for e in data["ledger"]])
        db.commit()

        counts = {
            name: db.scalar(select(func.count()).select_from(model))
            for name, model in [
                ("users", models.User),
                ("routes", models.Route),
                ("trips", models.Trip),
                ("bookings", models.Booking),
                ("ledger", models.Ledger),
            ]
        }
    return counts


if __name__ == "__main__":
    c = load()
    print(
        f"loaded: users={c['users']} routes={c['routes']} trips={c['trips']} "
        f"bookings={c['bookings']} ledger={c['ledger']}"
    )