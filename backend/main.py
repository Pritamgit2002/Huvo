"""FastAPI application.

This is the only server in the project. The frontend is a static Next.js export
with no route handlers of its own - every model call, tool call and piece of
session state lives here.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import agent, analytics, store, stream, voice
from .config import PROJECT_ROOT, get_settings
from .models import (
    AnalyticsReport,
    ChatRequest,
    SessionResponse,
    SpeakRequest,
    TranscriptionResult,
)

settings = get_settings()

app = FastAPI(
    title="Northstar Homes - AI Sales Agent",
    description="Conversational sales agent for the Northstar One project, Sector 79 Gurugram.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_origin_regex=settings.allowed_origin_regex,
    # No cookies or auth headers are ever sent, so credentials stay off. This
    # also keeps a wildcard origin legal, which it would not be otherwise.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["x-vercel-ai-ui-message-stream"],
)


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "ok": True,
        "model": settings.llm_model,
        "force_booking_failure": settings.force_booking_failure,
        "voice_enabled": settings.voice_enabled,
        "stt_model": settings.stt_model,
        "tts_model": settings.tts_model,
    }


@app.post("/api/session")
async def new_session() -> dict[str, str]:
    return {"session_id": store.create_session().id}


@app.get("/api/session/{session_id}", response_model=SessionResponse)
async def read_session(session_id: str) -> SessionResponse:
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    return SessionResponse(
        session_id=session.id,
        state=session.state,
        transcript=session.transcript,
        mode=session.mode,
        ended=session.ended,
    )


@app.post("/api/chat")
async def chat(request: ChatRequest) -> StreamingResponse:
    """Stream one agent turn in the AI SDK UI message stream format."""
    session = store.get_or_create(request.session_id)
    return StreamingResponse(
        agent.run_turn(session, request.message, request.mode),
        media_type="text/event-stream",
        headers=stream.STREAM_HEADERS,
    )


@app.post("/api/voice/transcribe", response_model=TranscriptionResult)
async def transcribe(audio: UploadFile = File(...)) -> TranscriptionResult:
    """Speech to text for the customer's side of a voice conversation."""
    try:
        return await voice.transcribe(await audio.read(), audio.content_type)
    except voice.VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/voice/speak")
async def speak(request: SpeakRequest) -> Response:
    """Text to speech for the agent's side. Returns MP3 audio."""
    try:
        audio = await voice.synthesize(request.text)
    except voice.VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/session/{session_id}/end", response_model=AnalyticsReport)
async def end_session(session_id: str) -> AnalyticsReport:
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    if not session.transcript:
        raise HTTPException(status_code=400, detail="Nothing to analyse yet")
    session.ended = True
    return await analytics.analyse(session)


# Serve the built frontend when it exists, so the whole demo runs as one process.
_static = PROJECT_ROOT / "frontend" / "out"
if _static.is_dir():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="frontend")
