"""Tier 1 — REST endpoint behavioral coverage."""


def _new_case(client, **overrides):
    payload = {
        "caller_name": "Daniel Lurie",
        "phone": "(415) 555-0199",
        "issue_type": "pothole",
        "address": "680 Indiana St",
        "department": "Public Works",
    }
    payload.update(overrides)
    r = client.post("/cases", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_create_and_get_case(client):
    c = _new_case(client)
    assert c["status"] == "new"
    assert c["id"] >= 1
    d = client.get(f"/cases/{c['id']}").json()
    assert d["caller_name"] == "Daniel Lurie"
    assert d["transcript"] == []
    # CaseEvent of kind 'created' is recorded
    assert any(e["kind"] == "created" for e in d["events"])


def test_list_cases_search_and_filter(client):
    _new_case(client, caller_name="Alice", issue_type="missed trash", department="Public Works")
    _new_case(client, caller_name="Bob",   issue_type="loose dog",    department="Animal Control")
    _new_case(client, caller_name="Carol", issue_type="pothole",      department="Public Works")

    all_cases = client.get("/cases").json()
    assert len(all_cases) == 3

    # Substring search
    pothole = client.get("/cases", params={"q": "pothole"}).json()
    assert {c["caller_name"] for c in pothole} == {"Carol"}

    # Status filter
    client.patch(f"/cases/{all_cases[0]['id']}", json={"status": "resolved"})
    resolved = client.get("/cases", params={"status": "resolved"}).json()
    assert len(resolved) == 1
    assert resolved[0]["status"] == "resolved"


def test_status_transitions_full_machine(client):
    c = _new_case(client)
    cid = c["id"]
    for s in ("in_progress", "escalated", "resolved"):
        r = client.patch(f"/cases/{cid}", json={"status": s})
        assert r.status_code == 200
        assert r.json()["status"] == s
    detail = client.get(f"/cases/{cid}").json()
    # All three status_changed events are recorded.
    statuses = [e for e in detail["events"] if e["kind"] == "status_changed"]
    assert [e["new_value"] for e in statuses] == ["in_progress", "escalated", "resolved"]


def test_status_validation(client):
    c = _new_case(client)
    r = client.patch(f"/cases/{c['id']}", json={"status": "bogus"})
    assert r.status_code == 400


def test_404s(client):
    assert client.get("/cases/9999").status_code == 404
    assert client.patch("/cases/9999", json={"status": "new"}).status_code == 404
    assert client.post("/cases/9999/transcript", json={"role": "caller", "text": "hi"}).status_code == 404


def test_transcript_append(client):
    c = _new_case(client)
    cid = c["id"]
    r1 = client.post(f"/cases/{cid}/transcript", json={"role": "caller", "text": "hi"})
    r2 = client.post(f"/cases/{cid}/transcript", json={"role": "agent",  "text": "hello"})
    assert r1.status_code == 201 and r2.status_code == 201
    detail = client.get(f"/cases/{cid}").json()
    assert [t["text"] for t in detail["transcript"]] == ["hi", "hello"]


def test_transcript_role_validation(client):
    c = _new_case(client)
    r = client.post(f"/cases/{c['id']}/transcript", json={"role": "ghost", "text": "boo"})
    assert r.status_code == 422  # Pydantic regex


def test_phone_lookup(client):
    _new_case(client, phone="(415) 555-0199", caller_name="A")
    _new_case(client, phone="(415) 555-0199", caller_name="B")  # later
    r = client.get("/cases/lookup/by-phone/(415) 555-0199")
    assert r.status_code == 200
    # Most recent first
    assert r.json()["caller_name"] == "B"

    r = client.get("/cases/lookup/by-phone/(555) 000-0000")
    assert r.status_code == 404


def test_token_minting(client):
    r = client.post("/token", json={"identity": "caller-1", "room": "effigov-1"})
    assert r.status_code == 200
    data = r.json()
    assert data["identity"] == "caller-1"
    assert data["room"] == "effigov-1"
    assert data["token"] and "." in data["token"]


def test_overview_aggregates(client):
    a = _new_case(client, department="Public Works")
    b = _new_case(client, department="Public Works")
    c = _new_case(client, department="Animal Control")
    client.patch(f"/cases/{a['id']}", json={"status": "resolved"})
    client.patch(f"/cases/{b['id']}", json={"status": "escalated"})
    o = client.get("/overview").json()
    assert o["total_calls"] == 3
    assert o["resolved_independently_pct"] > 0
    assert o["escalated_pct"] > 0
    depts = {d["department"]: d["count"] for d in o["top_departments"]}
    assert depts["Public Works"] == 2


def test_add_note_and_summary(client):
    c = _new_case(client)
    cid = c["id"]
    client.post(f"/cases/{cid}/note", json={"note": "called back"})
    client.post(f"/cases/{cid}/note", json={"note": "left vm"})
    client.post(f"/cases/{cid}/summary", json={"summary": "Pothole reported at 680 Indiana."})
    d = client.get(f"/cases/{cid}").json()
    assert "called back" in d["notes"] and "left vm" in d["notes"]
    assert d["summary"] == "Pothole reported at 680 Indiana."
    kinds = {e["kind"] for e in d["events"]}
    assert "note_added" in kinds and "summary_set" in kinds


def test_partial_patch_does_not_clear_fields(client):
    c = _new_case(client)
    cid = c["id"]
    client.patch(f"/cases/{cid}", json={"notes": "callback Tuesday"})
    d = client.get(f"/cases/{cid}").json()
    assert d["caller_name"] == "Daniel Lurie"
    assert d["notes"] == "callback Tuesday"


def test_live_call_lifecycle(client):
    """call_started toggles is_live True; call_ended toggles it False; the
    /live_calls snapshot reflects the in-memory set."""
    c = _new_case(client)
    cid = c["id"]
    assert c["is_live"] is False
    assert client.get("/live_calls").json() == []

    r = client.post(f"/cases/{cid}/call_started")
    assert r.status_code == 200 and r.json()["is_live"] is True
    assert client.get("/live_calls").json() == [cid]
    assert client.get(f"/cases/{cid}").json()["is_live"] is True

    r = client.post(f"/cases/{cid}/call_ended")
    assert r.status_code == 200 and r.json()["is_live"] is False
    assert client.get("/live_calls").json() == []
    assert client.get(f"/cases/{cid}").json()["is_live"] is False


def test_live_call_lifecycle_404s(client):
    assert client.post("/cases/9999/call_started").status_code == 404
    assert client.post("/cases/9999/call_ended").status_code == 404


def test_live_call_lookup_by_phone_does_not_set_live(client):
    """Lookups read state, they don't start calls."""
    c = _new_case(client, phone="(415) 555-9090")
    cid = c["id"]
    looked = client.get("/cases/lookup/by-phone/4155559090").json()
    assert looked["id"] == cid
    assert looked["is_live"] is False
    assert client.get("/live_calls").json() == []


def test_create_case_enqueues_geocode(client):
    """When a case is created with an address, the geocoder worker is asked to
    resolve it. We swap in a deterministic fake to avoid hitting the real
    Photon service in tests."""
    from app import geocoder as gc

    calls: list[str] = []

    async def fake(address: str):
        calls.append(address)
        return (37.77, -122.42)

    gc.set_geocoder(fake)
    # Run the worker fast for the test.
    gc.worker._min_interval = 0.0

    r = client.post("/cases", json={"caller_name": "x", "address": "200 Larkin St"})
    cid = r.json()["id"]

    import time
    for _ in range(60):
        c = client.get(f"/cases/{cid}").json()
        if c["lat"] is not None:
            break
        time.sleep(0.1)

    c = client.get(f"/cases/{cid}").json()
    assert c["lat"] == 37.77 and c["lng"] == -122.42, f"case never geocoded: {c}, calls={calls}"
    assert "200 Larkin St" in calls


def test_create_empty_case_allowed(client):
    """Staff can manually create a case with NO fields filled in; backend must
    accept it so an admin can log a barebones case from the dashboard."""
    r = client.post("/cases", json={})
    assert r.status_code == 201
    d = r.json()
    assert d["id"] >= 1
    assert d["status"] == "new"
    assert d["caller_name"] is None
    assert d["phone"] is None
    assert d["issue_type"] is None


def test_create_partial_case_only_name(client):
    """Staff often only have a name when they hang up; that's still a valid case."""
    r = client.post("/cases", json={"caller_name": "Walk-in caller"})
    assert r.status_code == 201
    d = r.json()
    assert d["caller_name"] == "Walk-in caller"
    assert d["phone"] is None
    assert d["status"] == "new"


def test_fuzzy_phone_lookup_handles_stt_errors(client):
    """An extra digit (STT misheard "415-555-3082" → "41555553082") still
    resolves to the right case."""
    c = _new_case(client, caller_name="Marcus", phone="(415) 555-3082")
    cid = c["id"]
    looked = client.get("/cases/lookup/by-phone/41555553082").json()
    assert looked["id"] == cid
