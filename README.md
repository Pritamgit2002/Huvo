# Northstar Homes — AI Sales Agent

A conversational AI sales agent for a fictional real-estate project, **Northstar One** in
Sector 79, Gurugram. It qualifies leads, answers questions using only verified facts, handles
objections in English, Hindi and Hinglish, books site visits through a tool, recovers when a
booking fails, and produces a structured lead record when the conversation ends.

Built for the Huvo AI Forward Deployed Engineer assignment.

---

## Quick start

**1. Backend** (this is the only server)

```bash
python3 -m venv venv && source venv/bin/activate && pip install -r backend/requirements.txt
```

```bash
cp .env.example .env
```

Put your provider key in `.env`, then:

```bash
uvicorn backend.main:app --reload --port 8000
```

**2. Frontend** (second terminal)

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:3000.

**Single-process alternative.** `npm run build` inside `frontend/` produces a static export in
`frontend/out`, which the FastAPI app mounts automatically. After building, `uvicorn
backend.main:app --port 8000` serves the whole thing on http://localhost:8000 with nothing else
running.

---

## Deploying

One repository, two services. The frontend is a static export, so it can go on any static host; the
backend is the only thing that runs code.

### Backend on Render

`render.yaml` in the repo root is a ready blueprint — point Render at the repo and it picks it up.
Manually, the settings are:

| Setting | Value |
|---|---|
| Root directory | *(leave empty — repo root)* |
| Build command | `pip install -r backend/requirements.txt` |
| Start command | `uvicorn backend.main:app --host 0.0.0.0 --port $PORT` |
| Health check | `/api/health` |

Set `OPENAI_API_KEY` in the Render dashboard, never in the repo. Set `ALLOWED_ORIGINS` to your
frontend URL, and `ALLOWED_ORIGIN_REGEX` to `https://.*\.vercel\.app` if you want preview
deployments to work too.

Note that `$PORT` must be honoured — Render assigns the port and a hardcoded 8000 will fail health
checks.

### Frontend on Vercel

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Framework preset | Next.js (auto-detected — leave it alone) |
| Build / output settings | leave at defaults |
| Environment variable | `NEXT_PUBLIC_API_URL=https://your-api.onrender.com` |

Do not override Vercel's Output Directory. `next.config.ts` sets `output: "export"`, and Vercel's
Next.js builder understands that on its own — pointing Output Directory at `out` makes it look for
`routes-manifest.json` in the wrong place and the deploy fails after an otherwise successful build.

`NEXT_PUBLIC_API_URL` is read at **build** time, not run time, so changing it needs a redeploy.

### Things that bite

- **Free Render instances sleep** after about fifteen minutes idle, and the next request takes
  roughly a minute to wake them. Open the app and send one message a few minutes before any demo.
- **In-memory sessions do not survive a restart or a second instance.** Fine for a single free
  instance; move `backend/store.py` to Redis before scaling.
- **Voice needs https on both ends.** Vercel and Render both provide it. A browser will block audio
  fetched over http from an https page.
- **CORS covers the browser only.** `curl` will work even when the browser is blocked, so trust the
  browser console over a successful curl.
- Diagnostics work against a deployed backend too:
  `https://your-app.vercel.app/mic-test.html?api=https://your-api.onrender.com`

---

## Using any model

Every model call goes through [LiteLLM](https://docs.litellm.ai), so the provider is one line of
config. No code changes:

```bash
LLM_MODEL=gpt-5.4-mini                    # OPENAI_API_KEY  (the tested default)
LLM_MODEL=gpt-4o                          # OPENAI_API_KEY
LLM_MODEL=claude-sonnet-4-5               # ANTHROPIC_API_KEY
LLM_MODEL=gemini/gemini-2.5-flash         # GEMINI_API_KEY
LLM_MODEL=groq/llama-3.3-70b-versatile    # GROQ_API_KEY
LLM_MODEL=ollama/llama3                   # no key, runs locally
```

Tool schemas are emitted with `$ref`s flattened so that stricter providers accept them too, and a
parameter a model rejects is dropped and the call retried — the GPT-5 line refuses `temperature`
outright, which would otherwise make a model swap fail on the very first call.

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

One user turn: the client posts a message and a session id → the server loads that session's
transcript → system prompt + generated runtime context + history + tool schemas go to the model →
text deltas stream straight through → any tool call is executed server-side, streamed to the UI as
a status chip, and fed back into the loop (capped at four steps) → session state is persisted and
pushed to the client as a custom `data-session` stream part.

The **server owns the transcript**. The client only ever sends the newest message. Conversation
memory is graded in this assignment, so it should not be something the client can tamper with, and
the analytics pass needs a transcript it can trust.

### Why Next.js *and* mandatory FastAPI

The assignment requires a FastAPI backend. The Vercel AI SDK is a TypeScript library, so this
needs care:

- **AI SDK Core** (`streamText`) is a *server* library. Using it would make the backend Node, which
  the brief rules out. It is not used here.
- **AI SDK UI** (`@ai-sdk/react`'s `useChat`) is a *client* library. That is what this project uses.

FastAPI therefore implements the AI SDK's UI Message Stream wire protocol by hand
(`backend/stream.py`): SSE frames, the `x-vercel-ai-ui-message-stream: v1` header, and the
`text-*`, `tool-*` and `data-*` part types. Vercel's own `next-fastapi` example still emits the
superseded v4 prefix format and could not be used as a reference — see
[vercel/ai#7496](https://github.com/vercel/ai/issues/7496).

To leave no doubt about the constraint: **there is no `app/api/` directory and no Next.js route
handler anywhere in this repo.** The frontend is configured with `output: "export"`, so it compiles
to static HTML/CSS/JS with no Node server involved at all.

---

## The prompt

The prompt is the primary deliverable, so it lives in its own reviewable file rather than buried in
code: [`prompts/system_prompt.md`](prompts/system_prompt.md). It is loaded from disk at request time.

Design decisions worth calling out:

**Written for voice first.** The brief asks for one prompt that serves both chat and voice. Voice is
the stricter medium, so the whole prompt is written to that bar: no Markdown, no bullets, no emojis,
two to four sentences per turn, exactly one question per turn, and numbers written the way they are
spoken ("one crore thirty five lakh onwards", never "₹1,35,00,000"). Anything that satisfies a
text-to-speech engine also reads fine in a chat window.

**Unknowns are enumerated, not implied.** Telling a model "don't hallucinate" does not work; it
fills gaps unless the gaps are named. The prompt lists the five known facts, then explicitly names
around twenty-five things the agent does *not* know — possession date, RERA number, carpet area,
amenities, metro distance, discounts, payment plans, and so on. Two unknowns in one conversation is
a hard escalation trigger, which converts the biggest weakness into a handover.

**Language mirroring by script.** Hinglish is not translated Hindi — it is Hindi in Roman letters
with English words mixed in. The prompt matches the customer's script, follows their *latest*
message rather than their first, never announces a switch, and never "corrects" Hinglish into
formal Hindi.

**A booking is only real when the tool says so.** The agent is forbidden from claiming a visit is
booked, or inventing a reference, until `book_site_visit` returns a confirmation. On failure it
apologises once and offers the alternative slots the tool supplied; on a second failure it stops
retrying, captures the preferred slot, escalates, and says plainly that it is not yet confirmed.

**Objections have a fixed shape** — acknowledge, answer truthfully, one small step forward — with a
hard rule against countering the same objection twice. Eight real objections are handled by name.

### Runtime context

Two things the prompt file cannot know are appended by the server on every turn
(`backend/agent.py`):

1. **Today's date**, the day of the week, and the resolved dates for the next seven days. Without
   this the agent cannot turn "this Saturday" into a real booking date. Visiting hours and the
   Monday closure come from the booking system, so stating them is not an invented fact.
2. **A compact summary of what has already been learned**, so a detail given twenty turns ago is not
   lost, and nothing is asked twice.

### Guardrails enforced in code, not only in the prompt

Prompt rules are best-effort. Three behaviours matter too much to leave to persuasion:

| Rule | Enforcement |
|---|---|
| Never contact someone who opted out | Once `do_not_contact` is set, `/api/chat` returns a fixed line and **never calls the model again** |
| Replies must be speakable | A streaming Markdown stripper (`backend/voice_safe.py`) removes asterisks, bullets and headings as tokens pass |
| No filler openers | A gate holds back the opening sentence and drops it if it is pure filler ("I'd be happy to help with that.") — see the note below |
| Stop after two failed bookings | Tracked in session state, and an explicit instruction is injected into the next turn |

The filler gate earned its place empirically. On the first real scenario run the agent obeyed every
numbered rule in the prompt's OUTPUT FORMAT block but kept drifting back to "I'd be happy to help
with that" and "great choice", which were only banned in the prose near the bottom. Moving the ban
into the numbered block fixed most of it; the gate handles the residue. On a call those openers cost
the listener a second before any content arrives, so they are worth removing deterministically.

---

## Voice

The brief asks for a text bot whose *prompt* also works for voice. Voice mode is included because it
is the only way to actually demonstrate that claim rather than assert it: the same system prompt,
unchanged, drives both.

Turn it on with the **Voice mode** switch, then use **Hold a conversation** to talk. Speech goes to
`/api/voice/transcribe`, the reply comes back through `/api/voice/speak` and plays automatically.
Speaking again cuts the agent off mid-sentence, as it would on a real call.

Both directions run through LiteLLM, so speech follows the same one-env-var provider rule as the
chat model (`STT_MODEL`, `TTS_MODEL`, `TTS_VOICE`).

**What changes between chat and voice:** exactly one thing. The request carries `mode: "voice"`, and
the server appends a short block to the runtime context telling the agent it is on a call — listener
not reader, two or three sentences, digits read one at a time, match the spoken language rather than
any script. The prompt file itself is identical. That separation is the point.

**Model choice matters more than expected here.** `whisper-1` transcribes Indian-accented Hinglish
badly — "Bhai mujhe teen BHK chahiye" came back as "भयमज, 3 BHK, 6 HEI" — so the default is
`gpt-4o-transcribe`, which handles the same audio cleanly and is about twice as fast.

**Language is deliberately not pinned for transcription.** Customers switch between English, Hindi
and Hinglish mid-sentence; forcing a language makes code-mixed speech transcribe badly. Whisper
detects it, and the detected language is kept. A short domain hint (project name, "crore", "lakh",
"site visit") is passed to improve accuracy on the vocabulary this conversation actually uses.

**Recordings are re-encoded to WAV in the browser before upload.** MediaRecorder output is a live
stream rather than a finished file — Chromium's webm carries no duration in its header and Safari
emits fragmented mp4 — and speech models reject those often enough to matter ("Audio file might be
corrupted or unsupported"). The browser is the one piece of software guaranteed to decode its own
recording, so the audio is decoded locally and sent as plain 16 kHz mono WAV. That removes the
container question entirely, and happens to be both the format speech models prefer and much smaller
on the wire. If local decoding fails the original is sent unchanged, and the server retries once with
`whisper-1`, which is more forgiving about container quirks.

**Silence is treated as silence.** This one is worth knowing about: transcription models fill silence
by continuing whatever prompt they were given, so a microphone that is permitted but not actually
capturing comes back as the domain hint itself — confident nonsense rather than an error. Two guards
catch it. The browser meters the input signal live while recording and refuses to send a recording
that never rose above the noise floor, and the server discards a transcript that is mostly hint
vocabulary. The most common cause on macOS is the browser holding permission while the OS has not
granted the browser microphone access, in which case `getUserMedia` succeeds and hands back a track
of pure zeros.

**If the microphone misbehaves**, open <http://localhost:3000/mic-test.html>. It reports what the
browser actually does — permission state, recordable containers, whether the track is muted at
source, live input level, recorded byte count — and then transcribes a five-second sample. The app
links to it from any voice error.

Note that macOS microphone permission is **per application**. Granting it to Chrome does nothing for
Safari or Arc; each needs its own grant, and the browser must be fully quit and reopened afterwards.
Safari records `audio/mp4` rather than webm, which the upload handles.

**Degradation.** If the server cannot produce audio — no key, no credits, or a model your account
cannot reach — the browser's own `speechSynthesis` takes over rather than voice silently breaking.
The microphone is released as soon as recording stops, and on unmount.

---

## Tools

| Tool | Behaviour |
|---|---|
| `book_site_visit` | Books a visit, or fails with a reason and two to three alternative slots |
| `escalate_to_human` | Marks the lead for the sales team |
| `set_do_not_contact` | Records an opt-out and short-circuits all further model calls |

Argument schemas are generated from the same Pydantic models that validate the arguments coming
back, so the advertised contract and the validation cannot drift. Invalid arguments are returned to
the model as a readable tool result it can retry from — never as a 500.

### Booking failures are deterministic on purpose

A failure you cannot reproduce is useless in a demo, so nothing here is random
(`backend/booking.py`). Bookings fail when: `FORCE_BOOKING_FAILURE=true`; the date or time is
malformed; the date is in the past or more than 30 days out; it is a Monday (site closed); it is
outside 10:00–17:00; or the slot is already taken (Saturday 16:00, Sunday mornings, or anything
booked earlier in the same run). Every failure returns alternatives, because the prompt tells the
agent to offer them.

---

## Analytics

Ending a conversation runs a second, separate, non-streaming pass
([`prompts/analytics_prompt.md`](prompts/analytics_prompt.md)) over the transcript and tool log. It
is deliberately not the same call as the agent: the agent is tuned for talking and should never be
thinking about JSON mid-conversation.

The output is validated against a Pydantic model, with one repair attempt on malformed JSON and a
fallback built from known system state so analytics can never 500. Fields cover lead details,
language, requirement (with budget as real rupee numbers), qualification and interest score with
reasoning, site-visit status, objections, follow-up, escalation, opt-out, outcome, a two-sentence
summary, and a recommended next action.

The field worth highlighting is **`unanswered_questions`** — everything the customer asked that the
agent had no facts for. That is how you find out what is missing from the knowledge base.

Site-visit status is taken from what the booking tool actually returned, not from what the agent
said, so the record cannot inherit an agent's mistake.

---

## Tests

```bash
pytest tests/                      # 36 unit tests, no API key, no network
python tests/run_scenarios.py      # 9 behavioural scenarios against a real model
```

`pytest` covers the booking simulator's failure modes and the agent loop with the LLM faked out —
stream well-formedness, the tool round-trip, Markdown stripping across chunk boundaries, filler
stripping (including a price like "1.35 crore" not being mistaken for a sentence end), the opt-out
short-circuit, and the step cap. The voice endpoints are tested with the speech models mocked,
covering container-format handling, oversized audio, and a provider failure becoming a 503 rather
than a 500.

`run_scenarios.py` drives real conversations and writes [`TEST_RESULTS.md`](TEST_RESULTS.md) in the
input / expected behaviour / actual output format the brief asks for. Assertions are behavioural
rather than exact-string, because a model may phrase a correct answer differently each run: did the
right tool fire, is the reply free of Markdown, is it in the expected script, did it avoid inventing
a possession date, did it stack two questions.

---

## Assumptions

- The five facts in the brief are the agent's entire knowledge base. Everything else is unknown.
- Site visit hours (10:00–17:00, on the hour, closed Mondays) are operational data owned by the
  booking system, not facts the agent invents.
- The bot is inbound chat, but the prompt is written to serve outbound voice unchanged.
- "Simulate a site-visit booking" means a realistic in-memory booking system, not a calendar
  integration.
- Analytics runs on an explicit "end conversation" action rather than trying to detect an ending.

## Known limitations

- **Sessions are in-memory.** A restart loses them. Swapping `backend/store.py` for Redis or
  Postgres is a four-function change.
- **No authentication or rate limiting.** Out of scope for the assignment.
- Bookings are simulated; no calendar, SMS or email is sent.
- Analytics costs one extra model call per conversation.
- Scenario tests call a real model, so they cost tokens and are not perfectly deterministic.
- Voice is push-to-talk in a browser, not telephony. There is no phone number, no barge-in during
  the agent's own turn beyond stopping playback, and no streaming STT — the recording is sent once
  you stop speaking.
- Speech recognition needs a secure context, so voice works on `localhost` or over https, not over
  plain http on a LAN address. Embedded preview panes often block microphone access outright; open
  the app in Chrome directly for voice.
- `gpt-4o-transcribe` does not return a detected language, so `conversation.language_used` in
  analytics is inferred from the transcript text rather than from the speech model.
- The Markdown stripper is intentionally blunt; it removes a line-leading `#` even in the rare case
  where it was meant literally.
- The filler gate only strips a *leading* filler sentence. A compliment in the middle of a reply
  ("Saturday is a great choice") is left to the prompt, which gets it right most but not all of the
  time.

## AI tools used

Claude Code (Opus) was used throughout — for drafting and iterating the system prompt, scaffolding
the FastAPI backend and Next.js UI, and writing the tests. The AI SDK stream protocol, the
`useChat` transport API and LiteLLM's streamed tool-call behaviour were verified against current
documentation rather than assumed, which is how the outdated official FastAPI example was caught.

## Project structure

```
prompts/          system_prompt.md, analytics_prompt.md   ← the primary deliverable
backend/          FastAPI app: agent loop, tools, booking sim, stream encoder, voice
frontend/         Next.js static export, AI SDK useChat client, mic + playback
tests/            unit tests + behavioural scenario runner
TEST_RESULTS.md   generated by tests/run_scenarios.py
```
