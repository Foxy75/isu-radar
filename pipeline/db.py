"""Database engine helpers for the IsuRadar pipeline."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from pipeline.models import Base

load_dotenv()

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://isu_radar:isu_radar@localhost:5432/isu_radar"
)


def get_database_url() -> str:
    """Return the database URL from the environment.

    Falls back to the local Docker Compose development database.
    """
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def get_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine for the given or configured database."""
    return create_engine(database_url or get_database_url(), pool_pre_ping=True)


def create_all(engine: Engine) -> None:
    """Create every known table on the given engine."""
    Base.metadata.create_all(engine)


def get_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a session factory bound to the given engine."""
    return sessionmaker(bind=engine, expire_on_commit=False)
