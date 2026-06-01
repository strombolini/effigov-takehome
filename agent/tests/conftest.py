"""Bring up the real FastAPI backend in a background thread for every test
module so the agent's @function_tool HTTP calls hit a live API."""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

# Make the sibling backend importable.
REPO = Path(__file__).resolve().parents[2]
BACKEND_SRC = REPO / "backend"
sys.path.insert(0, str(BACKEND_SRC))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def backend_url():
    tmpdir = tempfile.mkdtemp()
    db = os.path.join(tmpdir, f"agent-tests-{uuid.uuid4().hex[:8]}.db")
    os.environ["EFFIGOV_DB_PATH"] = db

    # Reload backend modules with the new DB path.
    import importlib
    import app.db, app.main  # noqa: F401
    importlib.reload(app.db)
    importlib.reload(app.main)
    from app.main import app

    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    # Wait for it to come up.
    for _ in range(50):
        try:
            if httpx.get(f"{url}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError("backend never started")

    os.environ["EFFIGOV_BACKEND_URL"] = url
    # Point the agent module at this URL even if it was already imported.
    import importlib as _il
    import agent as agent_mod
    agent_mod.BACKEND_URL = url
    _il.reload(agent_mod) if False else None  # keep imports stable

    yield url

    server.should_exit = True
    t.join(timeout=2)


@pytest.fixture
def fresh_db(backend_url):
    """Reset the DB between tests by truncating tables (we keep the same server)."""
    from sqlmodel import Session, delete
    import app.db as db_mod
    from app.models import Case, TranscriptEntry, CaseEvent

    with Session(db_mod.engine) as s:
        s.exec(delete(TranscriptEntry))
        s.exec(delete(CaseEvent))
        s.exec(delete(Case))
        s.commit()
    yield
