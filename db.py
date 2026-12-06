"""Database layer: engine, session factory, declarative base and get_db()."""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./seatdesk.db")

# SQLite refuses to be used from a second thread unless we allow it;
# FastAPI runs requests in worker threads, so we switch that check off for SQLite.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Every model class in models.py inherits from this."""


def get_db():
    """Open a session, hand it to the caller, and always close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()