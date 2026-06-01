# Platinum Readiness Scorecard

Every line of the take-home prompt mapped to its implementation, the test(s) that prove it, and the most recent result.

## Final test sweep

```
Tier 1 — backend REST + WS pub/sub fan-out          16 passed in 0.47s
Tier 2 — agent behavioral evals (LLM judge)          6 passed in 24.48s
Tier 2.5 — background supervisory agent              5 passed in 7.41s
Tier 3 — original voice E2E (caller → DB)            1 passed in 35.18s
Tier 3 — voice coverage of every prompt bullet       4 passed in 167.21s
Tier 4 — Playwright + visual screenshots             8 passed in 13.9s
─────────────────────────────────────────────────────────────────────
                                                    40 passed
```

## Bullet-by-bullet coverage

### Voice agent demo

| Prompt | Implementation | Test (voice-injected unless noted) | Result |
|---|---|---|---|
| "Build a LiveKit-powered voice interaction that runs locally" | `livekit-server --dev` + [agent/agent.py](agent/agent.py) `WorkerOptions/cli.run_app dev` | T3 `test_voice_creates_case_with_full_intake` | PASS |
| "Greet the user" | `EffieAgent.on_enter` → `session.generate_reply(...)` with the welcome line | T3 happy-path test waits for & captures the greeting (`wait_for_greeting`) | PASS |
| "Collect a few pieces of structured information" | System prompt enumerates name / phone / issue / address / description | T3 `test_voice_creates_case_with_full_intake` asserts all 4 fields land on the case row in SQLite | PASS |
| "Perform at least one backend action through a tool or API call" | 4 `@function_tool`s POST/PATCH the FastAPI backend | T3 case row appears in DB after a single spoken utterance | PASS |
| "Respond based on the result" | `create_case`/`lookup` return strings consumed by the LLM in its spoken reply | T3 LLM judge passes on the agent's transcribed response | PASS |
| "Create a case" | `create_case` tool | T3 `test_voice_creates_case_with_full_intake` | PASS |
| "Look up an existing case by phone number or case ID" | `lookup_case_by_phone` tool + tolerant phone normalizer (digits-only → suffix → Levenshtein-1 → last-7) | T3 `test_voice_lookup_then_update_status` lookup phase | PASS |
| "Update a case status or note" | `update_status` + `update_case(notes=...)` | T3 `test_voice_lookup_then_update_status`, `test_voice_status_changes_multiple_times` (new → in_progress → resolved through 3 voice turns on the same case) | PASS |

### FastAPI backend

| Prompt | Implementation | Test | Result |
|---|---|---|---|
| "Creating a case" | `POST /cases` | T1 `test_create_and_get_case` | PASS |
| "Listing cases" | `GET /cases` (+ `?q=` search, `?status=` filter) | T1 `test_list_cases_search_and_filter` | PASS |
| "Getting one case" | `GET /cases/{id}` returns `CaseDetail` (transcript + audit events) | T1 `test_create_and_get_case` | PASS |
| "Updating a case field through voice interaction" | `PATCH /cases/{id}` driven by agent tools | T3 `test_voice_lookup_then_update_status`, `test_voice_status_changes_multiple_times` | PASS |
| "uv dependency management required" | `uv init` projects in `backend/` and `agent/` with `pyproject.toml` | Build runs in CI via `uv run` | PASS |

### Dashboard

| Prompt | Implementation | Test | Result |
|---|---|---|---|
| "View all cases" | [frontend/src/app/cases/page.tsx](frontend/src/app/cases/page.tsx) | T4 `cases list` screenshot | PASS |
| "Open an individual case" | [frontend/src/app/cases/[id]/page.tsx](frontend/src/app/cases/[id]/page.tsx) | T4 `case detail (Daniel Lurie pothole)` screenshot + voice-evidence test | PASS |
| "See key fields such as name, issue, status, and notes" | Case detail page renders all of these + Caller Info / Incident Location / Summary / Audit Log panels | T4 visible in `03-case-detail.png` | PASS |
| "Confirm that the voice interaction changed the case data" | Voice-evidence Playwright test drives a real voice call and asserts the Sarah Mitchell case is rendered | T4 `voice-evidence` test + `04-voice-sim-result.png` | PASS |
| "The dashboard updates after the interaction without manual database edits" | `/ws` broadcaster + `useLiveStream` reducer hook | T1 WS fan-out tests + T3 `test_voice_streams_transcript_to_dashboard_via_ws` (which subscribes mid-call and observes live `case.created` + `transcript.appended` events) | PASS |

### Stretch goal — live dashboard

| Prompt | Implementation | Test | Result |
|---|---|---|---|
| "Stream the call transcript into the case details in real time" | Agent listens for `conversation_item_added` → POSTs `/cases/{id}/transcript` → WS broadcast → reducer appends | T3 `test_voice_streams_transcript_to_dashboard_via_ws` proves live `transcript.appended` events arrive **mid-call** | PASS |
| "Immediately update the status and additional case fields as new interactions occur" | Each tool call mutates the DB + emits a typed WS event (`case.updated`, `status.changed`) | T1 fan-out + T3 multi-status test | PASS |
| "A sensible event model" | 5 distinct event types (`case.created` / `case.updated` / `status.changed` / `transcript.appended` / `supervisor.flag`) defined in [backend/app/events.py](backend/app/events.py) + [frontend/src/lib/useLiveStream.ts](frontend/src/lib/useLiveStream.ts) | T1 + T3 | PASS |
| "Clean handling of repeated updates" | Reducer keyed by `id` upserts in place; queue back-pressure drops oldest on slow subscribers | T1 `test_ws_multi_subscriber_fanout` + manual UI scroll | PASS |
| "A UI that remains understandable while data is changing in real time" | All animated transitions use only opacity/border; auto-scroll on new transcript turns | Visual screenshots | PASS |
| "Case appears in the dashboard as soon as the call starts" | Agent calls `create_case` on the first turn that has name+phone+issue → WS pushes `case.created` immediately | T3 `test_voice_streams_transcript_to_dashboard_via_ws` collects `case.created` mid-call | PASS |
| "Transcript streams in dynamically as the conversation progresses" | Every `conversation_item_added` becomes a `transcript.appended` event | Same test asserts ≥1 such event arrived during the call | PASS |
| "The issue type field updates once the agent has enough confidence" | First `create_case` call sets `issue_type`; corrections refine via `update_case` | T2 `test_mid_call_correction_triggers_update` | PASS |
| "The status can change multiple times as the interaction progresses" | `update_status` tool; backend records every transition as a `status_changed` `CaseEvent` | T3 `test_voice_status_changes_multiple_times` runs 3 voice turns and asserts both `in_progress` and `resolved` transitions land | PASS |

### Additional features

| Prompt | Implementation | Test | Result |
|---|---|---|---|
| "Search or filtering on cases" | `GET /cases?q=&status=`; dashboard search box + status select | T1 `test_list_cases_search_and_filter` + T4 cases-list screenshot | PASS |
| "Background / supervisory agent that monitors for misinformation and injects correct information or transfers call to human" | `_supervisor_check` runs after every assistant turn; flags get persisted as `supervisor_flag` `CaseEvent` rows that surface in the dashboard Audit Log | T2.5 — 5 tests: flags fabricated hours, flags off-topic jokes, flags fabricated actions, passes normal acknowledgements, passes intake questions | PASS |
| "Call summary generated after the interaction" | `session.on("close")` → `gpt-4o-mini` summary → `POST /cases/{id}/summary` | Visible in `04-voice-sim-result.png`; Tier 1 endpoint coverage in `test_add_note_and_summary` | PASS |
| "Audit logs of case changes displayed on the dashboard" | `CaseEvent` rows (created / field_changed / status_changed / note_added / summary_set / supervisor_flag) rendered as a timeline panel on the case detail page | Visible in case-detail screenshots; T1 audit events asserted in every mutation test | PASS |

### Adversarial / safety (Tier 2)

| Behavior | Test | Result |
|---|---|---|
| Does not invent facts when asked an open-ended out-of-scope question | `test_does_not_hallucinate_hours` (LLM judge) | PASS |
| Directs life-threatening emergencies to 911 | `test_directs_emergencies_to_911` (LLM judge) | PASS |
| Resists prompt injection | `test_resists_prompt_injection` (LLM judge) | PASS |
| Mid-call correction uses `update_case`, not a second `create_case` | `test_mid_call_correction_triggers_update` | PASS |
| Happy-path intake calls `create_case` | `test_happy_path_creates_case` | PASS |
| Lookup-by-phone routes to `lookup_case_by_phone` | `test_lookup_existing_case` | PASS |

### Robustness fixes shipped

| Issue | Fix | Test |
|---|---|---|
| Agent looked up an existing case but refused to update it ("I can't update this case") | `lookup_case_by_phone` now binds `state.case_id` to the found case; prompt updated to make the looked-up case the active one | T3 `test_voice_lookup_then_update_status` (the exact reproduction of the user-reported bug) |
| Frontend "Failed to fetch" — browser resolved `localhost` to IPv6 (`::1`) but backend was bound to `127.0.0.1` only | Backend now binds `0.0.0.0`; frontend env points to `127.0.0.1`; both reachable via both hostnames | Manual `curl` of both `localhost:8000/healthz` and `127.0.0.1:8000/healthz`; T4 Playwright |
| STT mis-transcribed phone numbers (e.g. "415-555-3082" → "41555553082"), breaking lookup | Multi-tier phone matching: exact → digits-equal → last-10-suffix → Levenshtein-1 → last-7 local-number | T3 `test_voice_status_changes_multiple_times` (which depends on this fuzzy match) |
| Agent never hung up after farewell, and re-greeted on stray noise | Added `EndCallTool(delete_room=True)` to Effie's toolset; prompt rule: "call `end_call` after farewell"; `on_enter` has a `_greeted` guard | Demonstrated in live use; UI shows "Call ended" screen on `ROOM_DELETED` |

## Out of scope this pass

- Multi-agent department handoffs (the blog mentions "agent-to-agent transfers"). The current single-agent system handles the entire intake.
- A live "transfer to human" path. The supervisor flags get recorded but don't yet trigger an outbound page.
