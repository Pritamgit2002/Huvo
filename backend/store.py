"""In-memory session store.

Deliberately a plain dict: the assignment asks for a simple bot, and swapping
this for Redis or Postgres later means reimplementing four functions. Sessions
are lost on restart - documented as a known limitation in the README.
"""

from __future__ import annotations

import uuid
from typing import Any

from .models import Session, Turn

_SESSIONS: dict[str, Session] = {}


def create_session() -> Session:
    session = Session(id=uuid.uuid4().hex[:12])
    _SESSIONS[session.id] = session
    return session


def get_session(session_id: str) -> Session | None:
    return _SESSIONS.get(session_id)


def get_or_create(session_id: str | None) -> Session:
    if session_id and session_id in _SESSIONS:
        return _SESSIONS[session_id]
    session = create_session()
    if session_id:
        # Honour a client-supplied id so the frontend can generate one up front.
        _SESSIONS.pop(session.id, None)
        session.id = session_id
        _SESSIONS[session_id] = session
    return session


def append_provider_message(session: Session, message: dict[str, Any]) -> None:
    """Append a raw provider-format message (keeps tool_call ids intact)."""
    session.messages.append(message)


def append_turn(
    session: Session,
    role: str,
    content: str,
    tool_name: str | None = None,
) -> None:
    """Append to the human-readable transcript used by analytics and the UI."""
    session.transcript.append(Turn(role=role, content=content, tool_name=tool_name))


def reset() -> None:
    """Test helper."""
    _SESSIONS.clear()
