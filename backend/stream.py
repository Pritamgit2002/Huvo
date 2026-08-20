"""Encoder for the AI SDK UI Message Stream protocol (SSE).

The frontend uses @ai-sdk/react's useChat, whose default transport speaks this
protocol. The AI SDK's *server* helpers are TypeScript-only and this project's
backend must be FastAPI, so the wire format is emitted here by hand.

Vercel's own next-fastapi example still emits the superseded v4 prefix format
("0:{text}") and cannot be used as a reference - see vercel/ai#7496. This
implementation follows the current published specification:

    header:  x-vercel-ai-ui-message-stream: v1
    frame:   data: {json}\\n\\n
    end:     data: [DONE]\\n\\n
"""

from __future__ import annotations

import json
from typing import Any

STREAM_HEADERS = {
    "x-vercel-ai-ui-message-stream": "v1",
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # stop nginx-style proxies buffering the stream
}


def _frame(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"


def start(message_id: str) -> str:
    return _frame({"type": "start", "messageId": message_id})


def start_step() -> str:
    return _frame({"type": "start-step"})


def finish_step() -> str:
    return _frame({"type": "finish-step"})


def finish() -> str:
    return _frame({"type": "finish"})


def done() -> str:
    return "data: [DONE]\n\n"


def text_start(text_id: str) -> str:
    return _frame({"type": "text-start", "id": text_id})


def text_delta(text_id: str, delta: str) -> str:
    return _frame({"type": "text-delta", "id": text_id, "delta": delta})


def text_end(text_id: str) -> str:
    return _frame({"type": "text-end", "id": text_id})


def tool_input_available(tool_call_id: str, tool_name: str, payload: Any) -> str:
    return _frame(
        {
            "type": "tool-input-available",
            "toolCallId": tool_call_id,
            "toolName": tool_name,
            "input": payload,
        }
    )


def tool_output_available(tool_call_id: str, output: Any) -> str:
    return _frame(
        {"type": "tool-output-available", "toolCallId": tool_call_id, "output": output}
    )


def data_session(state: Any) -> str:
    """Custom data part carrying lead state, so the UI can show what the agent remembers."""
    payload = state.model_dump(mode="json") if hasattr(state, "model_dump") else state
    return _frame({"type": "data-session", "data": payload})


def error(message: str) -> str:
    return _frame({"type": "error", "errorText": message})
