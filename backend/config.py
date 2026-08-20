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

    # Any LiteLLM-supported model string works here: gpt-4o, claude-sonnet-4-5,
    # gemini/gemini-2.5-flash, groq/llama-3.3-70b-versatile, ollama/llama3 ...
    llm_model: str = "gpt-4o"
    llm_temperature: float = 0.6
    llm_max_tokens: int = 400

    # A cheaper/stricter model can be used for the analytics extraction pass.
    analytics_model: str | None = None

    # Provider keys. Only the one matching llm_model needs a value.
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None

    # Demo controls.
    force_booking_failure: bool = False

    # Agent loop safety valve: how many tool round-trips per user turn.
    max_agent_steps: int = 4

    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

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
