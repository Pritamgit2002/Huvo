"""Application settings, loaded from environment / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = PROJECT_ROOT / "prompts"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Any LiteLLM-supported model string works here: gpt-5.4-mini, gpt-4o,
    # claude-sonnet-4-5, gemini/gemini-2.5-flash, ollama/llama3 ...
    # gpt-5.4-mini is the default because it is what TEST_RESULTS.md was
    # generated against: fast enough for voice, and reliable at tool calling.
    llm_model: str = "gpt-5.4-mini"
    llm_temperature: float = 0.6
    llm_max_tokens: int = 400

    # A cheaper/stricter model can be used for the analytics extraction pass.
    analytics_model: str | None = None

    # Provider keys. Only the one matching llm_model needs a value.
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None

    # Voice. Speech-to-text and text-to-speech also go through LiteLLM, so the
    # provider swaps the same way the chat model does.
    voice_enabled: bool = True
    # gpt-4o-transcribe, not whisper-1: on Indian-accented Hinglish whisper-1
    # produces near-garbage ("भयमज, 3 BHK, 6 HEI") where this transcribes
    # cleanly, and it is roughly twice as fast.
    stt_model: str = "gpt-4o-transcribe"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "nova"
    tts_instructions: str = (
        "You are a warm, unhurried Indian pre-sales consultant on a phone call. "
        "Speak naturally and conversationally, at a relaxed pace. "
        "Pronounce Hindi and Hinglish words the way a native speaker from Delhi would."
    )
    # OpenAI's audio upload ceiling; reject earlier rather than at the provider.
    max_audio_bytes: int = 25 * 1024 * 1024

    # Demo controls.
    force_booking_failure: bool = False

    # Agent loop safety valve: how many tool round-trips per user turn.
    max_agent_steps: int = 4

    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    # Vercel gives every deployment its own hostname, so preview builds cannot be
    # listed one by one. Set this to something like
    # https://.*\.vercel\.app to let them all through.
    allowed_origin_regex: str | None = None

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def analytics_model_name(self) -> str:
        return self.analytics_model or self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_prompt(name: str) -> str:
    """Read a prompt file from prompts/.

    Prompts live on disk rather than in code because the prompt is the primary
    deliverable of this project - it should be reviewable and diffable on its own.
    Everything above the first '---' divider is editor-facing notes, not prompt.
    """
    raw = (PROMPTS_DIR / name).read_text(encoding="utf-8")
    if "\n---\n" in raw:
        raw = raw.split("\n---\n", 1)[1]
    return raw.strip()
