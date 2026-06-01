"""Asynchronous geocoder worker.

Cases are enqueued by id. A single worker coroutine pops one at a time, hits
the OpenStreetMap-based **Photon** service (`photon.komoot.io`), persists
`lat`/`lng` on the case row, and publishes a `case.updated` event so the
dashboard map can pin the marker.

Why Photon instead of Nominatim: the public Nominatim service has aggressive
varnish-level rate limiting that 429s anyone past ~1 req/sec across the whole
internet; on a take-home demo network behind shared NAT we get blocked in
seconds. Photon is the OSM-recommended alternative for embedded geocoding —
same OSM data, no key, no per-IP throttling.

This is intentionally simple — one worker, in-memory queue, no Redis. If the
backend restarts we re-enqueue every case that still lacks `geocoded_at`,
so we recover seamlessly.

Pluggable: `set_geocoder(fn)` lets tests substitute a deterministic fake so
they never hit the public service.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import Awaitable, Callable, Optional

import httpx
from sqlmodel import Session, select

from .db import engine
from .events import broker
from .models import Case, utcnow

logger = logging.getLogger("effigov.geocoder")
# Mirror our logs to stdout so they show up in the uvicorn console — uvicorn
# doesn't propagate arbitrary logger names by default.
if not logger.handlers:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(logging.Formatter("[geocoder] %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)
    logger.propagate = False

# Geocoder function signature: address -> (lat, lng) or None.
GeocoderFn = Callable[[str], Awaitable[Optional[tuple[float, float]]]]

# San Francisco center — we bias all queries toward this to keep results local.
_SF_LAT, _SF_LNG = 37.7749, -122.4194

_PHOTON_URL = "https://photon.komoot.io/api/"
_USER_AGENT = "EffiGov-Demo/1.0"


async def photon_geocode(address: str) -> Optional[tuple[float, float]]:
    """Photon (OSM) call. Returns (lat, lng) or None. We append ", San
    Francisco" so intersections like 'Folsom and 4th' resolve to the right
    city."""
    q = address
    if "san francisco" not in q.lower():
        q = f"{q}, San Francisco"
    params = {
        "q": q,
        "limit": 1,
        "lat": _SF_LAT,
        "lon": _SF_LNG,
        "location_bias_scale": 0.4,
    }
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get(
                _PHOTON_URL,
                params=params,
                headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
            )
            if r.status_code != 200:
                logger.warning("photon %d for %r", r.status_code, address)
                return None
            data = r.json()
            feats = data.get("features") or []
            if not feats:
                return None
            lng, lat = feats[0]["geometry"]["coordinates"][:2]
            return float(lat), float(lng)
    except Exception as e:
        logger.warning("photon failed for %r: %s", address, e)
        return None


# Mutable so tests can swap it.
_geocoder_fn: GeocoderFn = photon_geocode


def set_geocoder(fn: GeocoderFn) -> None:
    """Test hook: install a deterministic geocoder."""
    global _geocoder_fn
    _geocoder_fn = fn


class GeocoderWorker:
    """Single coroutine that drains a queue of case_ids and geocodes each one,
    sleeping `min_interval_s` seconds between Nominatim calls."""

    def __init__(self, min_interval_s: float = 0.25) -> None:
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._enqueued: set[int] = set()
        self._task: Optional[asyncio.Task] = None
        self._min_interval = min_interval_s
        self._stopped = asyncio.Event()

    def enqueue(self, case_id: int) -> None:
        if case_id in self._enqueued:
            return
        self._enqueued.add(case_id)
        try:
            self._queue.put_nowait(case_id)
        except asyncio.QueueFull:
            self._enqueued.discard(case_id)

    async def start(self) -> None:
        # Pick up every case that has an address but no resolved lat/lng.
        # Crucially we key on `lat IS NULL` (the result) instead of
        # `geocoded_at IS NULL` (the attempt) — that way an earlier upstream
        # outage doesn't permanently lock a case out of being retried.
        with Session(engine) as session:
            rows = session.exec(
                select(Case.id).where(
                    Case.address.is_not(None), Case.lat.is_(None)
                )
            ).all()
        for cid in rows:
            self.enqueue(cid)
        self._task = asyncio.create_task(self._run(), name="geocoder-worker")
        logger.info("geocoder worker started; %d cases queued", len(rows))

    async def stop(self) -> None:
        self._stopped.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self) -> None:
        last_call = 0.0
        loop = asyncio.get_event_loop()
        while not self._stopped.is_set():
            try:
                case_id = await asyncio.wait_for(self._queue.get(), timeout=2.0)
            except asyncio.TimeoutError:
                continue

            try:
                # Rate limit before hitting Nominatim.
                gap = self._min_interval - (loop.time() - last_call)
                if gap > 0:
                    await asyncio.sleep(gap)

                with Session(engine) as session:
                    case = session.get(Case, case_id)
                    if not case or not case.address:
                        continue
                    if case.lat is not None and case.lng is not None:
                        continue  # already geocoded

                    coord = await _geocoder_fn(case.address)
                    last_call = loop.time()
                    if coord is None:
                        # Leave lat/lng AND geocoded_at null so a later restart
                        # (or live retry) will try this case again. Continue
                        # draining the rest of the queue.
                        continue

                    case.lat, case.lng = coord
                    case.geocoded_at = utcnow()
                    case.updated_at = utcnow()
                    session.add(case)
                    session.commit()
                    session.refresh(case)
                    logger.info("geocoded #%s %r -> %.5f, %.5f", case.id, case.address, coord[0], coord[1])

                    # Broadcast so any open dashboard updates immediately.
                    from .services import _to_out  # local import avoids cycle
                    out = _to_out(case).model_dump(mode="json")
                    await broker.publish(
                        {"type": "case.updated", "case": out, "changed": ["lat", "lng"]}
                    )
            except Exception as e:
                logger.warning("geocoder loop error: %s", e)
            finally:
                self._enqueued.discard(case_id)


worker = GeocoderWorker()
