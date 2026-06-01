"""LiveKit JWT minting. Uses the official livekit-api shape so the local
livekit-server --dev (devkey/secret) accepts our token.
"""

from __future__ import annotations

import os
import time
import uuid

import jwt

LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "devkey")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "secret")
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "ws://localhost:7880")


def mint_token(identity: str | None = None, room: str | None = None, ttl_seconds: int = 60 * 60) -> dict:
    ident = identity or f"caller-{uuid.uuid4().hex[:8]}"
    room_name = room or f"effigov-{uuid.uuid4().hex[:8]}"
    now = int(time.time())
    payload = {
        "iss": LIVEKIT_API_KEY,
        "sub": ident,
        "iat": now,
        "nbf": now - 5,
        "exp": now + ttl_seconds,
        "name": ident,
        "video": {
            "room": room_name,
            "roomJoin": True,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    token = jwt.encode(payload, LIVEKIT_API_SECRET, algorithm="HS256")
    return {"token": token, "url": LIVEKIT_URL, "room": room_name, "identity": ident}
