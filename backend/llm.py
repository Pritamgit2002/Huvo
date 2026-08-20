"""Provider-agnostic LLM access.

Every model call in this project goes through LiteLLM, which normalises the
OpenAI chat-completions shape - messages, tools, tool_calls, streaming deltas -
across OpenAI, Anthropic, Gemini, Groq, Bedrock and local models. Switching
provider is a one-line change in .env; no code changes.
"""

from __future__ import annotations

import os
import re
from typing import Any, AsyncIterator

import litellm

from .config import get_settings

# LiteLLM is chatty on import and retries noisily by default.
litellm.suppress_debug_info = True
litellm.drop_params = True  # silently drop params a given provider doesn't support

# LiteLLM's drop_params only knows about restrictions it has been taught. Newer
# models arrive with their own - the GPT-5 line rejects `temperature` outright -
# so an unsupported parameter is also recovered from at runtime, by reading the
# name out of the error and retrying without it. Without this, swapping to a
# newer model fails on the first call.
_UNSUPPORTED_PARAM = re.compile(r"[Uu]nsupported parameter: '([^']+)'")


def _unsupported_param(error: str) -> str | None:
    match = _UNSUPPORTED_PARAM.search(error)
    return match.group(1) if match else None


async def _complete_with_retry(**kwargs: Any) -> Any:
    """Call the model, dropping any parameter it rejects and trying again."""
    attempted: set[str] = set()
    while True:
        try:
            return await litellm.acompletion(**kwargs)
        except Exception as exc:  # noqa: BLE001
            param = _unsupported_param(str(exc))
            if param is None or param in attempted or param not in kwargs:
                raise
            attempted.add(param)
            kwargs.pop(param)


def export_provider_keys() -> None:
    """LiteLLM reads provider credentials from the environment."""
    settings = get_settings()
    for env_name, value in (
        ("OPENAI_API_KEY", settings.openai_api_key),
        ("ANTHROPIC_API_KEY", settings.anthropic_api_key),
        ("GEMINI_API_KEY", settings.gemini_api_key),
        ("GROQ_API_KEY", settings.groq_api_key),
    ):
        if value and not os.environ.get(env_name):
            os.environ[env_name] = value


async def stream_chat(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> AsyncIterator[Any]:
    """Stream a chat completion. Yields raw LiteLLM chunks."""
    export_provider_keys()
    settings = get_settings()

    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens,
        "stream": True,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    response = await _complete_with_retry(**kwargs)
    async for chunk in response:
        yield chunk


async def complete_json(prompt: str, user_content: str) -> str:
    """One-shot, non-streaming call that must return a JSON object.

    Used by the analytics pass. Kept separate from the conversational path so
    the agent never has to think about JSON mid-conversation.
    """
    export_provider_keys()
    settings = get_settings()

    response = await _complete_with_retry(
        model=settings.analytics_model_name,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_content},
        ],
        temperature=0,
        max_tokens=1600,
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content or "{}"


def reassemble(chunks: list[Any], messages: list[dict[str, Any]]) -> Any:
    """Rebuild a complete ModelResponse from streamed chunks.

    Streamed tool calls arrive fragmented - arguments split across chunks and
    keyed by index, with only the first chunk carrying the call id. LiteLLM's
    chunk builder handles that reassembly, so we don't hand-roll it.
    """
    return litellm.stream_chunk_builder(chunks, messages=messages)
