# EffiGov — Local Voice AI Platform Demo

A working recreation of the EffiGov voice-AI workflow for local government:
a LiveKit voice agent that intakes 311-style service requests, a FastAPI +
SQLite backend, and a polished Next.js dashboard. Every interaction the agent
has updates the database in real time, and the dashboard streams those updates
via WebSocket.

## What's in the box

| Component | Stack | Path |
|---|---|---|
| Voice agent | LiveKit Agents 1.5 · **Deepgram nova-3** STT · **OpenAI gpt-4o-mini** LLM · **Cartesia sonic-3** TTS · Silero VAD | [agent/agent.py](agent/agent.py) |
| Backend | FastAPI · SQLModel · SQLite (WAL) · WebSocket pub/sub | [backend/app/](backend/app/) |
| Dashboard | Next.js 16 (App Router · Turbopack) · TypeScript · Tailwind v4 · Recharts · @livekit/components-react | [frontend/src/app/](frontend/src/app/) |
| Local LiveKit | `livekit-server --dev` on `:7880` (devkey/secret) | — |

## Run it

```bash
# 1) One-time: install uv (https://docs.astral.sh/uv/) and livekit-server
#    (brew install livekit). Then drop your keys into .env (template in .env.example).

# 2) Launch everything
./dev.sh
```

Then open <http://localhost:3000> and click **Start Call** to talk to Effie.

The `dev.sh` runner brings up:

- `livekit-server --dev` on `:7880`
- FastAPI backend on `:8000`
- The Effie voice agent (registered as a worker)
- Next.js dashboard on `:3000`

## Architecture

```mermaid
flowchart LR
  caller["Caller mic OR<br/>simulated TTS voice"] --> room["LiveKit room<br/>(--dev)"]
  room --> agent["Effie agent<br/>Deepgram + GPT + Cartesia + Silero"]
  agent -->|"@function_tool"| api["FastAPI<br/>:8000"]
  agent -->|"transcript stream"| api
  api --> db["SQLite WAL"]
  api -->|"/ws broadcast"| dash["Next.js dashboard<br/>:3000"]
  api -->|"mints LiveKit JWT"| callpage["/call page"]
  callpage --> room
```

The agent's `@function_tool`s call backend HTTP endpoints, which write SQLite
and publish events on a single in-process pub/sub channel. The dashboard holds
a long-lived WebSocket subscription to that channel, so the case row, status
badge, and transcript bubbles update live during a call with no manual page
refresh.

## Dashboard pages

| Path | Purpose |
|---|---|
| `/` | **Overview** (main dashboard) — KPI cards, Top Routed Departments, Call Volume, Case Types |
| `/cases` | Searchable / filterable case triage table |
| `/cases/[id]` | Single case detail — live streaming transcript, incident location + map, caller info, generated call summary, staff status control |
| `/call` | LiveKit voice UI to talk to Effie |

Screenshots: [docs/screenshots/](docs/screenshots/)

## Tests

All four tiers run from the repo:

```bash
# Tier 1 — backend (REST + WS pub/sub fan-out)
( cd backend && uv run pytest -q )

# Tier 2 — agent behavioral evals with LLM judge (LiveKit's built-in framework)
( cd agent  && uv run pytest tests/test_agent_behavior.py -q )

# Tier 3 — full voice-simulation E2E (requires services up):
#   synthesizes a caller with OpenAI TTS (Nova) → publishes into a live
#   LiveKit room → captures the agent's audio → transcribes with Deepgram
#   → LLM-judges the reply → asserts the case in SQLite → measures latency
( cd agent  && uv run pytest tests/test_voice_simulation.py -q )

# Tier 4 — Playwright (frontend + screenshots)
( cd frontend && npx playwright test )
```

See [SCORING.md](SCORING.md) for the platinum readiness rubric mapping every
feature to its test(s).

## Repo layout

```
effigov/
├── backend/        # FastAPI + SQLite + WS broker
│   ├── app/        # main.py · models.py · services.py · events.py · tokens.py · schemas.py · db.py
│   └── tests/      # Tier 1: REST + WS pub/sub
├── agent/          # LiveKit voice agent
│   ├── agent.py    # Effie persona + @function_tools + transcript streaming + post-call summary
│   └── tests/      # Tier 2 behavioral + Tier 3 full voice E2E
├── frontend/       # Next.js dashboard (App Router, Tailwind v4)
│   ├── src/app/    # /, /cases, /cases/[id], /call
│   ├── src/lib/    # typed API client + WebSocket live-stream hook
│   └── e2e/        # Tier 4 Playwright + screenshots
├── docs/screenshots/
├── dev.sh          # one-command launcher
└── .env.example
```
