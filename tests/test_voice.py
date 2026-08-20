"""Voice endpoint tests. The speech models are mocked, so these need no key."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import litellm
import pytest
from fastapi.testclient import TestClient

from backend import store, voice
from backend.config import get_settings
from backend.main import app
from backend.models import ConversationMode


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


# --------------------------------------------------------------------------
# Container format handling
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "content_type,expected",
    [
        ("audio/webm;codecs=opus", "webm"),  # Chrome and Firefox
        ("audio/mp4", "mp4"),                # Safari
        ("audio/ogg", "ogg"),
        ("audio/wav", "wav"),
        (None, "webm"),                      # sensible fallback
        ("application/octet-stream", "webm"),
    ],
)
def test_extension_is_derived_from_the_browser_mime_type(content_type, expected):
    assert voice.extension_for(content_type) == expected


# --------------------------------------------------------------------------
# Transcription
# --------------------------------------------------------------------------

def test_transcribe_returns_text_and_detected_language(monkeypatch, client):
    captured = {}

    async def fake(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(text="  Mujhe 3 BHK chahiye  ", language="hindi", duration=2.5)

    monkeypatch.setattr(litellm, "atranscription", fake)

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Mujhe 3 BHK chahiye"
    assert body["language"] == "hindi"
    assert body["duration_seconds"] == 2.5

    # Language must NOT be pinned: code-mixed Hinglish transcribes badly when forced.
    assert captured.get("language") is None
    assert captured["file"][0].endswith(".webm")


def test_empty_audio_is_rejected_cleanly(client):
    response = client.post(
        "/api/voice/transcribe", files={"audio": ("clip.webm", b"", "audio/webm")}
    )
    assert response.status_code == 503
    assert "No audio" in response.json()["detail"]


def test_oversized_audio_is_rejected_before_the_provider(monkeypatch, client):
    monkeypatch.setattr(get_settings(), "max_audio_bytes", 10)

    async def explode(**kwargs):
        raise AssertionError("must not reach the provider")

    monkeypatch.setattr(litellm, "atranscription", explode)

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("clip.webm", b"x" * 50, "audio/webm")},
    )
    assert response.status_code == 503
    assert "too long" in response.json()["detail"]


def test_provider_failure_becomes_503_not_500(monkeypatch, client):
    async def explode(**kwargs):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(litellm, "atranscription", explode)

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("clip.webm", b"audio", "audio/webm")},
    )
    assert response.status_code == 503


# --------------------------------------------------------------------------
# Synthesis
# --------------------------------------------------------------------------

def test_speak_returns_mp3_audio(monkeypatch, client):
    async def fake(**kwargs):
        assert kwargs["response_format"] == "mp3"
        return SimpleNamespace(content=b"ID3-fake-mp3")

    monkeypatch.setattr(litellm, "aspeech", fake)

    response = client.post("/api/voice/speak", json={"text": "Hello, this is Riya."})

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == b"ID3-fake-mp3"


def test_speak_retries_without_instructions_when_the_model_rejects_them(monkeypatch):
    """Older speech models don't accept `instructions`; a swap must not break voice."""
    attempts = []

    async def fake(**kwargs):
        attempts.append(kwargs)
        if "instructions" in kwargs:
            raise RuntimeError("unsupported parameter: instructions")
        return SimpleNamespace(content=b"audio")

    monkeypatch.setattr(litellm, "aspeech", fake)

    assert asyncio.run(voice.synthesize("Namaste")) == b"audio"
    assert len(attempts) == 2
    assert "instructions" in attempts[0]
    assert "instructions" not in attempts[1]


def test_empty_text_is_rejected(client):
    response = client.post("/api/voice/speak", json={"text": "   "})
    assert response.status_code == 503


def test_voice_can_be_disabled(monkeypatch, client):
    monkeypatch.setattr(get_settings(), "voice_enabled", False)
    response = client.post("/api/voice/speak", json={"text": "hello"})
    assert response.status_code == 503
    assert "disabled" in response.json()["detail"]


# --------------------------------------------------------------------------
# Voice mode changes the prompt, not the agent
# --------------------------------------------------------------------------

def test_voice_mode_adds_call_guidance_to_the_same_system_prompt():
    from backend.agent import _runtime_context

    session = store.create_session()
    chat_context = _runtime_context(session)

    session.mode = ConversationMode.VOICE
    voice_context = _runtime_context(session)

    assert "THIS IS A VOICE CALL" not in chat_context
    assert "THIS IS A VOICE CALL" in voice_context
    assert "one digit at a time" in voice_context
    # The shared context survives in both.
    for context in (chat_context, voice_context):
        assert "Today is" in context


def test_chat_endpoint_records_the_mode(monkeypatch, client):
    from backend import llm

    async def fake_stream(messages, tools=None):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="ok"))])

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(
        llm,
        "reassemble",
        lambda chunks, messages: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))]
        ),
    )

    with client.stream(
        "POST", "/api/chat", json={"session_id": "v1", "message": "hi", "mode": "voice"}
    ) as response:
        list(response.iter_lines())

    assert client.get("/api/session/v1").json()["mode"] == "voice"


def test_transcription_falls_back_when_verbose_json_is_rejected(monkeypatch):
    """Some transcription models reject verbose_json; losing the detected
    language is better than losing transcription entirely."""
    calls = []

    async def fake(**kwargs):
        calls.append(kwargs)
        if kwargs.get("response_format") == "verbose_json":
            raise RuntimeError("response_format 'verbose_json' is not compatible")
        return SimpleNamespace(text="Mujhe 3 BHK chahiye")

    monkeypatch.setattr(litellm, "atranscription", fake)

    result = asyncio.run(voice.transcribe(b"audio", "audio/webm"))

    assert result.text == "Mujhe 3 BHK chahiye"
    assert result.language is None
    assert len(calls) == 2
    assert "response_format" not in calls[1]
    # The domain hint must survive the retry - it is what fixes Hinglish.
    assert calls[1]["prompt"] == voice.DOMAIN_HINT


def test_a_real_transcription_error_is_not_swallowed_by_the_fallback(monkeypatch):
    async def fake(**kwargs):
        raise RuntimeError("invalid api key")

    monkeypatch.setattr(litellm, "atranscription", fake)

    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(b"audio", "audio/webm"))


# --------------------------------------------------------------------------
# Silence must not become confident nonsense
# --------------------------------------------------------------------------

def test_prompt_echo_from_silence_is_discarded(monkeypatch, client):
    """A microphone producing no signal makes the model continue our own hint.

    Passing that on as if the customer had said it is worse than admitting
    nothing was heard, so it is discarded.
    """

    async def fake(**kwargs):
        return SimpleNamespace(text=voice.DOMAIN_HINT, language=None, duration=2.0)

    monkeypatch.setattr(litellm, "atranscription", fake)

    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("clip.webm", b"silent-audio", "audio/webm")},
    )
    assert response.status_code == 200
    assert response.json()["text"] == ""


@pytest.mark.parametrize(
    "text,discarded",
    [
        ("crore lakh site visit booking possession", True),
        ("Northstar Homes Northstar One Sector 79 Gurugram crore lakh RERA", True),
        ("site visit", False),           # too short to judge; a real utterance
        ("I want to book a site visit please", False),
        ("Mujhe 3 BHK chahiye Sector 79 mein", False),
        ("नमस्ते, मुझे दो बीएचके की कीमत जाननी है।", False),
    ],
)
def test_echo_detection_leaves_real_speech_alone(text, discarded):
    assert voice._is_prompt_echo(text) is discarded


def test_unreadable_container_retries_with_a_more_permissive_model(monkeypatch):
    """Chromium webm and Safari fragmented mp4 are refused by some models."""
    calls = []

    async def fake(**kwargs):
        calls.append(kwargs["model"])
        if kwargs["model"] != "whisper-1":
            raise RuntimeError("OpenAIException - Audio file might be corrupted or unsupported")
        return SimpleNamespace(text="I want a three BHK")

    monkeypatch.setattr(litellm, "atranscription", fake)
    monkeypatch.setattr(get_settings(), "stt_model", "gpt-4o-transcribe")

    result = asyncio.run(voice.transcribe(b"webm-bytes", "audio/webm"))

    assert result.text == "I want a three BHK"
    assert calls == ["gpt-4o-transcribe", "whisper-1"]


def test_when_both_models_fail_the_error_says_what_was_received(monkeypatch):
    async def fake(**kwargs):
        raise RuntimeError("OpenAIException - Audio file might be corrupted or unsupported")

    monkeypatch.setattr(litellm, "atranscription", fake)
    monkeypatch.setattr(get_settings(), "stt_model", "gpt-4o-transcribe")

    with pytest.raises(voice.VoiceError) as exc:
        asyncio.run(voice.transcribe(b"1234567890", "audio/webm"))

    message = str(exc.value)
    assert "10 bytes" in message          # size, to spot an empty upload
    assert "audio/webm" in message        # what the browser claimed
    assert "whisper-1" in message         # proof the fallback was tried
