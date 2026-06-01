"""SQLite engine + session helpers."""

from __future__ import annotations

import os
from contextlib import contextmanager

from sqlmodel import Session, SQLModel, create_engine

DB_PATH = os.environ.get("EFFIGOV_DB_PATH", "./effigov.db")
# SQLite in WAL mode handles our concurrent reader/writer pattern well.
DB_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DB_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)


def init_db() -> None:
    """Create tables if they don't exist; enable WAL for concurrent reads."""
    SQLModel.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        conn.exec_driver_sql("PRAGMA synchronous=NORMAL")


@contextmanager
def session_scope():
    with Session(engine) as session:
        yield session


def get_session():
    with Session(engine) as session:
        yield session
