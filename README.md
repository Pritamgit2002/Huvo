# Northstar Homes — AI Sales Agent

A conversational AI sales agent for a fictional real-estate project, **Northstar One** in
Sector 79, Gurugram. It qualifies leads, answers questions using only verified facts, handles
objections in English, Hindi and Hinglish, books site visits through a tool, recovers when a
booking fails, and produces a structured lead record when the conversation ends.

Built for the Huvo AI Forward Deployed Engineer assignment.

---

## How to run

**1. Backend** (the only server)

```bash
python3 -m venv venv && source venv/bin/activate && pip install -r backend/requirements.txt
cp .env.example .env   # put your provider key in .env
uvicorn backend.main:app --reload --port 8000
```

**2. Frontend** (second terminal)

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:3000.

**Single-process alternative.** `npm run build` inside `frontend/` produces a static export in
`frontend/out`, which FastAPI mounts automatically — after building, `uvicorn backend.main:app
--port 8000` serves everything from one process.

**Deploying:** `render.yaml` is a ready blueprint for the backend (Render). The frontend is a
static export and deploys to Vercel with root directory `frontend` and
`NEXT_PUBLIC_API_URL=https://your-api.onrender.com`. Free Render instances sleep after ~15 min
idle — wake the app before a demo.

**Any model:** every call goes through [LiteLLM](https://docs.litellm.ai), so switching provider
is one env var — `LLM_MODEL=gpt-5.4-mini`, `claude-sonnet-4-5`, `gemini/gemini-2.5-flash`,
`groq/llama-3.3-70b-versatile`, `ollama/llama3`, etc.

**Tests:**

```bash
pytest tests/                      # 36 unit tests, no API key, no network
python tests/run_scenarios.py      # 9 behavioural scenarios against a real model, writes TEST_RESULTS.md
```

---

## Architecture

```
Browser — Next.js (static export) + @ai-sdk/react useChat
   │  POST /api/chat  { session_id, message }
   ▼
FastAPI  ── the only server in this repo
   ├── agent loop ──► LiteLLM ──► OpenAI / Anthropic / Gemini / Groq / local
   │      ├── book_site_visit    ──► booking simulator (can fail deterministically)
   │      ├── escalate_to_human
   │      └── set_do_not_contact
   ├── streams back the AI SDK UI Message Stream (SSE)
   └── POST /api/session/{id}/end ──► analytics extractor ──► validated JSON
```

The server owns the transcript; the client only ever sends the newest message. FastAPI implements
the AI SDK's UI Message Stream wire protocol by hand (`backend/stream.py`), since AI SDK Core is a
Node-only library and the brief requires a FastAPI backend.

**The prompt** ([`prompts/system_prompt.md`](prompts/system_prompt.md)) is the primary
deliverable and is loaded from disk. It's written to voice-first constraints (no Markdown, short
turns, spoken-style numbers) so the same prompt drives chat and voice unchanged. Unknown facts are
enumerated explicitly rather than left implicit, two unknowns in one conversation triggers
escalation, and language mirroring follows the customer's script (English/Hindi/Hinglish).

**Guardrails enforced in code**, not just prompted: opt-out short-circuits all further model calls
(`do_not_contact`), a streaming Markdown stripper keeps replies speakable
(`backend/voice_safe.py`), a filler-opener gate drops lines like "I'd be happy to help", and two
failed bookings stop the retry loop.

**Voice mode** sends speech to `/api/voice/transcribe` and plays back through `/api/voice/speak`,
using the same LiteLLM pattern (`STT_MODEL`, `TTS_MODEL`). Audio is re-encoded to WAV in the
browser before upload since raw MediaRecorder output is often rejected by speech models. If
voice-out fails, the browser's own `speechSynthesis` takes over. A mic diagnostics page is at
`/mic-test.html`.

**Tools:** `book_site_visit` (books or returns alternatives on failure — failures are
deterministic, see `backend/booking.py`), `escalate_to_human`, `set_do_not_contact`. Argument
schemas are generated from the same Pydantic models that validate them.

**Analytics:** ending a conversation runs a separate non-streaming pass
([`prompts/analytics_prompt.md`](prompts/analytics_prompt.md)) over the transcript, validated
against a Pydantic model with a repair-then-fallback path so it can't 500. Includes
`unanswered_questions` — everything the customer asked that the agent had no facts for.

---

## Key assumptions

- The five facts in the brief are the agent's entire knowledge base; everything else is unknown.
- Site visit hours (10:00–17:00, on the hour, closed Mondays) are operational data owned by the
  booking system, not facts the agent invents.
- The bot is inbound chat, but the prompt is written to serve outbound voice unchanged.
- "Simulate a site-visit booking" means a realistic in-memory booking system, not a calendar
  integration.
- Analytics runs on an explicit "end conversation" action rather than trying to detect an ending.

## Known limitations

- **Sessions are in-memory** — a restart loses them. Swapping `backend/store.py` for Redis/Postgres
  is a small change.
- **No authentication or rate limiting** — out of scope for the assignment.
- Bookings are simulated; no calendar, SMS or email is sent.
- Analytics costs one extra model call per conversation.
- Scenario tests call a real model, so they cost tokens and aren't perfectly deterministic.
- Voice is push-to-talk in a browser, not telephony — no phone number, no true barge-in, no
  streaming STT.
- Voice needs a secure context (localhost or https); embedded preview panes often block mic access.
- `gpt-4o-transcribe` doesn't return a detected language, so `conversation.language_used` in
  analytics is inferred from transcript text instead.
- The Markdown stripper is blunt (e.g. strips a line-leading `#` even when meant literally).
- The filler gate only strips a _leading_ filler sentence; a mid-reply compliment is left to the
  prompt.

## AI tools used

Claude Code (Opus) was used throughout — drafting and iterating the system prompt, scaffolding the
FastAPI backend and Next.js UI, and writing the tests. The AI SDK stream protocol, `useChat`
transport API, and LiteLLM's streamed tool-call behaviour were verified against current
documentation rather than assumed.

## Project structure

```
prompts/          system_prompt.md, analytics_prompt.md   ← the primary deliverable
backend/          FastAPI app: agent loop, tools, booking sim, stream encoder, voice
frontend/         Next.js static export, AI SDK useChat client, mic + playback
tests/            unit tests + behavioural scenario runner
TEST_RESULTS.md   generated by tests/run_scenarios.py
```
