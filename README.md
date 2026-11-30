# Paali

**पाली** is Hindi for a work shift. Paali is a voice-first shift handover for Indian factories.

- The outgoing operator speaks a handover at the machine, in their own language, over
  shop-floor noise.
- The incoming operator hears it in theirs and acknowledges each safety note by saying it
  back.
- If nobody acknowledges a safety note within 15 minutes of shift start, Paali phones the
  supervisor, then the plant head.

Live: https://paali.vercel.app

## Run it with Docker

```bash
docker compose up --build
```

Then open http://localhost:3000. No keys are needed to start: the control room, the shop
floor, the shift clock, the record and the escalation ladder all work. Speaking needs LiveKit
and the speech keys; without them the page says voice is off. To turn voice on, copy
[.env.example](.env.example) to `.env`, fill it in, and also start the voice agent:

```bash
docker compose --profile voice up --build
```

## Try it without a phone

```bash
uv sync
```

```bash
uv run python scripts/simulate_shift.py
```

This runs a complete shift change in the terminal, offline, with deterministic stand-ins for
every model:

1. Ramesh hands over machine 4 in Hindi and asks about its history.
2. Selvi hears the note in Tamil and acknowledges it by saying the speed limit back.
3. Nobody acknowledges machine 1's steam leak, so at 06:15 Paali calls Karthik. He doesn't
   answer, Paali retries, and he takes it.
4. The log's hash chain is verified at the end.

To run the same shift change against the real services in `.env` (Sarvam, Jev, Claude):

```bash
uv run python scripts/simulate_shift.py --live
```

## Run the voice agent

Paali uses LiveKit Agents. The server creates each room and dispatches the agent into it.
Run each of these in its own terminal:

```bash
uv run paali-api
```

```bash
uv run paali-agent dev
```

Then drive a real push-to-talk handover through LiveKit with synthesised Hindi speech.
Optionally mix in machine noise:

```bash
uv run python scripts/voice_probe.py --noise-db 85
```

No real phone rings unless its number is on `DIAL_ALLOWLIST` and an outbound SIP trunk is
set. Demo plants (`/api/sandbox`) never dial.

## Stack

| Job | Service |
|---|---|
| Rooms, push-to-talk, phone calls | LiveKit Agents (Python), LiveKit Cloud India South, SIP trunk |
| Speech to text | Sarvam `saaras:v4`, streaming, codemix, with the plant's machine and part names as keyterms |
| Pulling fields from speech; machine memory | Sarvam `sarvam-105b-conversations` (tool calls) |
| Translation of short phrases | Sarvam `mayura:v1`, code-mixed mode, checked against a safety glossary |
| Voice | Cartesia `sonic-3.6-2026-08-27`, with Sarvam `bulbul:v3` as fallback |
| Yes/no decisions | Jev (TypeSafe) via pydantic-ai, after a keyword fast path |
| After-call checking | Claude Opus 5.5 (`claude-opus-5-5`) |
| Record | An append-only, hash-chained event log in SQLite (Postgres later) |

## Rules the code keeps

- **The machine is never spoken.** It comes from the tag that was scanned.
- **Models only fill in fields and pick from options.** Every sentence Paali says is written
  by code, in [src/paali/language/](src/paali/language/). So Paali can give no repair advice.
- **Code checks every field against the operator's words.** A number, phrase or "none" the
  operator didn't say is dropped and asked for again.
- **Nothing is saved without a yes at the read-back.** Nothing saved is ever edited; changes
  are new events.
- **A safety note always ends in an acknowledgement or an escalation, never neither.** A
  watchdog checks this.
- **Acknowledging is not making safe.** Paali says so every time.

## Deploy

One server runs the API (with the escalation scheduler) and the LiveKit voice agent as two
systemd services behind Caddy, from [deploy/](deploy/). Vercel fronts it: copy
[deploy/vercel/vercel.example.json](deploy/vercel/vercel.example.json) to
`deploy/vercel/vercel.json` with your server's host, and every path is routed there.

```bash
deploy/deploy.sh <server-ip>
```

Production secrets live in `/etc/paali/env` on the server. Its `DIAL_ALLOWLIST` is empty, so
no real phone can ring until a number is added.

## Layout

| Path | What it holds |
|---|---|
| `src/paali/domain` | The model and every event type |
| `src/paali/log` | The append-only, hash-chained event log, and recordings |
| `src/paali/views` | State folded from the log: the floor, shifts, the escalation ladder |
| `src/paali/language` | Every line Paali speaks, per language; numbers and glossary |
| `src/paali/understand` | Speech to fields, guards, yes/no decisions, translation, review |
| `src/paali/conversation` | Handover, briefing and escalation calls as state machines |
| `src/paali/render` | Notes rendered in each listener's language |
| `src/paali/escalation` | The scheduler and dialers (browser and SIP) |
| `src/paali/agent` | The LiveKit voice agent: push-to-talk, voices, capture |
| `src/paali/api` | The HTTP API and the demo plants |
| `src/paali/demo` | The seeded demo plant and offline stand-ins for every model |
| `web` | The control room and the supervisor console |
| `scripts` | An offline shift simulation and a voice probe |

## Develop

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

```bash
uv run pyright
```

Secrets live in `.env` (mode 600, git-ignored). [.env.example](.env.example) lists the
keys.
