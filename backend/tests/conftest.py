"""Fixture: a fresh isolated SQLite DB per test, and a TestClient with lifespan."""

from __future__ import annotations

import os
import tempfile
import uuid

import pytest


@pytest.fixture
def client(monkeypatch):
    tmpdir = tempfile.mkdtemp()
    db_path = os.path.join(tmpdir, f"test-{uuid.uuid4().hex[:8]}.db")
    monkeypatch.setenv("EFFIGOV_DB_PATH", db_path)

    # Reload db module + geocoder + main so each test gets a clean engine and
    # a fresh geocoder worker singleton (the worker holds a queue/task ref).
    import importlib
    import app.db as db_mod
    import app.geocoder as geo_mod
    import app.main as main_mod
    importlib.reload(db_mod)
    importlib.reload(geo_mod)
    importlib.reload(main_mod)

    from fastapi.testclient import TestClient

    with TestClient(main_mod.app) as c:
        yield c
