"""Speech in, speech out.

The assignment is a text bot, but the system prompt was written to be spoken:
no Markdown, short turns, one question at a time, numbers written the way they
are said. Voice mode is what proves that claim rather than merely asserting it -
the exact same prompt drives both, with only a short runtime note telling the
agent it is on a call.

Both directions go through LiteLLM, so speech follows the same
swap-the-provider-in-one-env-var rule as the chat model.
"""

from __future__ import annotations

import litellm

from .config import get_settings
from .models import TranscriptionResult

# Whisper accepts these container formats. Browsers overwhelmingly record webm
# (Chrome, Firefox) or mp4 (Safari), so the extension is derived from the
# browser's own MIME type rather than guessed.
_EXTENSION_BY_MIME = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "mp4",
    "audio/mpeg": "mp3",
    "audio/mpga": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/flac": "flac",
}


# More permissive about container quirks than the newer models, so it is worth
# one retry when a browser recording is rejected outright.
_FALLBACK_STT_MODEL = "whisper-1"

DOMAIN_HINT = (
    "Northstar Homes, Northstar One, Sector 79 Gurugram, 2 BHK, 3 BHK, "
    "crore, lakh, site visit, booking, possession, RERA."
)


class VoiceError(RuntimeError):
    """Raised when speech synthesis or transcription is unavailable."""


_HINT_WORDS = {w.strip(" ,.").lower() for w in DOMAIN_HINT.replace(",", " ").split() if w.strip()}


def _is_prompt_echo(text: str) -> bool:
    """Detect the model handing our own hint back to us.

    Transcription models fill silence by continuing whatever prompt they were
    given, so a microphone producing no signal comes back as the domain hint
    rather than as an error. Sending that on to the agent as if the customer
    had said it is far worse than admitting nothing was heard.
    """
    words = [w.strip(" ,.!?").lower() for w in text.split()]
    words = [w for w in words if w]
    # Short utterances are left alone: a customer may genuinely just say
    # "site visit". The echo is always a long run of hint vocabulary.
    if len(words) < 4 or len(words) > 40:
        return False
    overlap = sum(1 for w in words if w in _HINT_WORDS) / len(words)
    return overlap >= 0.75


def extension_for(content_type: str | None) -> str:
    base = (content_type or "").split(";")[0].strip().lower()
    return _EXTENSION_BY_MIME.get(base, "webm")


async def transcribe(audio: bytes, content_type: str | None) -> TranscriptionResult:
    """Turn recorded audio into text.

    The language is deliberately not pinned. Customers switch between English,
    Hindi and Hinglish mid-sentence, and forcing a language makes code-mixed
    speech transcribe badly. Whisper detects it, and we keep what it detected so
    the rest of the system knows which language the call is in.
    """
    settings = get_settings()
    if not settings.voice_enabled:
        raise VoiceError("Voice is disabled. Set VOICE_ENABLED=true to use it.")
    if not audio:
        raise VoiceError("No audio was received.")
    if len(audio) > settings.max_audio_bytes:
        raise VoiceError("That recording is too long. Please keep it under a minute or so.")

    from .llm import export_provider_keys

    export_provider_keys()

    filename = f"speech.{extension_for(content_type)}"
    kwargs: dict = {
        "model": settings.stt_model,
        "file": (filename, audio, content_type or "audio/webm"),
        # Nudges the model towards this conversation's vocabulary. It measurably
        # improves Hinglish: without it, "teen BHK" comes back as "आई एमाज तीन".
        "prompt": DOMAIN_HINT,
        # Carries the detected language back with the text.
        "response_format": "verbose_json",
    }

    received = f"{len(audio)} bytes, {content_type or 'unknown type'}, sent as {filename}"

    try:
        response = await litellm.atranscription(**kwargs)
    except Exception as exc:  # noqa: BLE001
        message = str(exc)

        # Some transcription models reject verbose_json. Losing the detected
        # language is far better than losing transcription entirely.
        if "verbose_json" in message:
            kwargs.pop("response_format")
            try:
                response = await litellm.atranscription(**kwargs)
            except Exception as retry_exc:  # noqa: BLE001
                raise VoiceError(
                    f"Could not transcribe the audio ({received}): {retry_exc}"
                ) from retry_exc

        # Browsers produce containers that some models refuse - Chromium webm
        # carries no duration header, Safari emits fragmented mp4. whisper-1 is
        # more forgiving, so it is worth one attempt before giving up.
        elif (
            "corrupted" in message or "unsupported" in message or "Invalid file format" in message
        ) and settings.stt_model != _FALLBACK_STT_MODEL:
            kwargs["model"] = _FALLBACK_STT_MODEL
            kwargs.pop("response_format", None)
            try:
                response = await litellm.atranscription(**kwargs)
            except Exception as retry_exc:  # noqa: BLE001
                raise VoiceError(
                    f"That audio could not be read ({received}). "
                    f"Tried {settings.stt_model} and {_FALLBACK_STT_MODEL}: {retry_exc}"
                ) from retry_exc

        else:
            raise VoiceError(f"Could not transcribe the audio ({received}): {exc}") from exc

    text = (getattr(response, "text", "") or "").strip()
    if _is_prompt_echo(text):
        text = ""
    language = getattr(response, "language", None)
    duration = getattr(response, "duration", None)
    return TranscriptionResult(
        text=text,
        language=str(language) if language else None,
        duration_seconds=float(duration) if duration else None,
    )


async def synthesize(text: str) -> bytes:
    """Turn an agent reply into speech.

    Replies arriving here are already free of Markdown - the prompt forbids it
    and backend/voice_safe.py strips it as it streams - so the text can go
    straight to the speech model without any cleanup step.
    """
    settings = get_settings()
    if not settings.voice_enabled:
        raise VoiceError("Voice is disabled. Set VOICE_ENABLED=true to use it.")

    spoken = text.strip()
    if not spoken:
        raise VoiceError("There is nothing to say.")
    # Guard against a runaway reply becoming an expensive audio call.
    if len(spoken) > 4000:
        spoken = spoken[:4000]

    from .llm import export_provider_keys

    export_provider_keys()

    kwargs = {
        "model": settings.tts_model,
        "input": spoken,
        "voice": settings.tts_voice,
        "response_format": "mp3",
    }
    if settings.tts_instructions:
        kwargs["instructions"] = settings.tts_instructions

    try:
        response = await litellm.aspeech(**kwargs)
    except Exception:  # noqa: BLE001
        # Older speech models reject `instructions`. Retry once without it
        # before giving up, so a model swap does not silently break voice.
        kwargs.pop("instructions", None)
        try:
            response = await litellm.aspeech(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise VoiceError(f"Could not generate speech: {exc}") from exc

    audio = getattr(response, "content", None)
    if audio is None and hasattr(response, "read"):
        audio = response.read()
    if not audio:
        raise VoiceError("The speech model returned no audio.")
    return bytes(audio)
