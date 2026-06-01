"""Tier 1 — Verify the /ws broadcast channel fans out events to all subscribers
when the REST endpoints mutate state."""


def _collect(ws, n: int):
    """Drain N non-hello events off the websocket. Pytest enforces overall timeout."""
    out = []
    while len(out) < n:
        data = ws.receive_json()
        if data.get("type") != "hello":
            out.append(data)
    return out


def test_ws_handshake_and_case_created(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        r = client.post(
            "/cases",
            json={"caller_name": "Daniel", "phone": "x", "issue_type": "pothole"},
        )
        cid = r.json()["id"]
        events = _collect(ws, 1)
        assert any(e["type"] == "case.created" and e["case"]["id"] == cid for e in events)


def test_ws_status_and_transcript_events(client):
    r = client.post("/cases", json={"caller_name": "Daniel", "issue_type": "pothole"})
    cid = r.json()["id"]
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()  # hello
        client.patch(f"/cases/{cid}", json={"status": "in_progress"})
        client.post(f"/cases/{cid}/transcript", json={"role": "caller", "text": "hi"})
        events = _collect(ws, 3)
        types = [e["type"] for e in events]
        assert "case.updated" in types
        assert "status.changed" in types
        assert "transcript.appended" in types


def test_ws_multi_subscriber_fanout(client):
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.receive_json(); ws2.receive_json()
        client.post("/cases", json={"caller_name": "Multi", "issue_type": "noise"})
        ev1 = _collect(ws1, 1)
        ev2 = _collect(ws2, 1)
        assert ev1 and ev2
        assert ev1[0]["type"] == "case.created" == ev2[0]["type"]
