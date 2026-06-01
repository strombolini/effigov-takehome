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
    """Create tables if they don't exist; enable WAL for concurrent reads.
    Also idempotently ALTER TABLE to add columns that were added in later
    versions of the schema — keeps existing dev DBs working without a
    migration tool."""
    SQLModel.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        conn.exec_driver_sql("PRAGMA synchronous=NORMAL")
        # Add nullable geo columns if they're not already on the case table.
        for sql in (
            "ALTER TABLE 'case' ADD COLUMN lat REAL",
            "ALTER TABLE 'case' ADD COLUMN lng REAL",
            "ALTER TABLE 'case' ADD COLUMN geocoded_at TIMESTAMP",
        ):
            try:
                conn.exec_driver_sql(sql)
            except Exception:
                pass  # column already exists


@contextmanager
def session_scope():
    with Session(engine) as session:
        yield session


def get_session():
    with Session(engine) as session:
        yield session
