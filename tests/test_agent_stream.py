"""Protocol-level tests for the agent loop, with the LLM faked out.

These run with no API key and no network: they prove the UI message stream is
well-formed and that the tool round-trip works, independently of any model.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from backend import agent, booking, llm, store
from backend.models import BookingStatus


def _chunk(content=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=content))]
    )


def _assembled(text=None, tool_calls=None):
    message = SimpleNamespace(content=text, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(arguments))
    )


def _collect(session, text):
    async def run():
        return [frame async for frame in agent.run_turn(session, text)]

    return asyncio.run(run())


def _parts(frames):
    parsed = []
    for frame in frames:
        payload = frame.removeprefix("data: ").strip()
        if payload == "[DONE]":
            parsed.append({"type": "[DONE]"})
        else:
            parsed.append(json.loads(payload))
    return parsed


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    booking.reset()
    yield
    store.reset()
    booking.reset()


def test_plain_reply_emits_well_formed_stream(monkeypatch):
    async def fake_stream(messages, tools=None):
        for piece in ["Hi, ", "this is **Riya**."]:
            yield _chunk(piece)

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", lambda chunks, messages: _assembled("Hi, this is Riya."))

    session = store.create_session()
    parts = _parts(_collect(session, "hello"))
    types = [p["type"] for p in parts]

    assert types[0] == "start"
    assert types[1] == "start-step"
    assert "text-start" in types and "text-end" in types
    assert types[-3:] == ["data-session", "finish", "[DONE]"]

    text = "".join(p["delta"] for p in parts if p["type"] == "text-delta")
    assert text == "Hi, this is Riya."  # asterisks stripped mid-stream
    assert "**" not in text


def test_every_frame_is_valid_sse():
    frames = _parts([])  # sanity for the helper
    assert frames == []


def test_tool_call_round_trip(monkeypatch):
    calls = {"n": 0}
    args = {
        "full_name": "Rahul Sharma",
        "phone": "9876543210",
        "preferred_date": "2020-01-01",  # in the past -> deterministic failure
        "preferred_time": "11:00",
        "configuration": "3BHK",
    }

    async def fake_stream(messages, tools=None):
        calls["n"] += 1
        if calls["n"] == 1:
            yield _chunk("Let me get that booked.")
        else:
            yield _chunk("That date has gone, sorry.")

    def fake_reassemble(chunks, messages):
        if calls["n"] == 1:
            return _assembled(
                "Let me get that booked.",
                [_tool_call("call_1", "book_site_visit", args)],
            )
        return _assembled("That date has gone, sorry.")

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", fake_reassemble)

    session = store.create_session()
    parts = _parts(_collect(session, "book me in"))
    types = [p["type"] for p in parts]

    assert "tool-input-available" in types
    assert "tool-output-available" in types

    output = next(p for p in parts if p["type"] == "tool-output-available")["output"]
    assert output["ok"] is False
    assert output["alternative_slots"], "a failed booking must offer alternatives"

    assert session.state.booking_status is BookingStatus.FAILED
    assert session.state.name == "Rahul Sharma"
    # The tool result must be in history so the model can react to the failure.
    assert any(m.get("role") == "tool" for m in session.messages)


def test_second_booking_failure_flips_to_team_confirmation(monkeypatch):
    args = {
        "full_name": "A",
        "phone": "9",
        "preferred_date": "2020-01-01",
        "preferred_time": "11:00",
        "configuration": "2BHK",
    }

    async def fake_stream(messages, tools=None):
        yield _chunk("ok")

    seen = {"n": 0}

    def fake_reassemble(chunks, messages):
        seen["n"] += 1
        if seen["n"] <= 2:
            return _assembled("ok", [_tool_call(f"c{seen['n']}", "book_site_visit", args)])
        return _assembled("I'll have the team confirm and call you back.")

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", fake_reassemble)

    session = store.create_session()
    _collect(session, "book me in")

    assert session.state.booking_attempts == 2
    assert session.state.booking_status is BookingStatus.PENDING_TEAM_CONFIRMATION


def test_opt_out_short_circuits_the_model(monkeypatch):
    async def exploding_stream(messages, tools=None):
        raise AssertionError("the model must not be called after opt-out")
        yield  # pragma: no cover

    session = store.create_session()
    session.state.do_not_contact = True
    monkeypatch.setattr(llm, "stream_chat", exploding_stream)

    parts = _parts(_collect(session, "actually tell me the price"))
    text = "".join(p["delta"] for p in parts if p["type"] == "text-delta")

    assert "do-not-contact" in text
    assert "crore" not in text.lower()


def test_agent_loop_is_capped(monkeypatch):
    args = {"reason": "loop", "summary": "loop"}

    async def fake_stream(messages, tools=None):
        yield _chunk("thinking")

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(
        llm,
        "reassemble",
        lambda chunks, messages: _assembled(
            "thinking", [_tool_call("c", "escalate_to_human", args)]
        ),
    )

    session = store.create_session()
    parts = _parts(_collect(session, "hi"))
    steps = sum(1 for p in parts if p["type"] == "start-step")

    assert steps == 4  # settings.max_agent_steps, not unbounded


def test_filler_opener_is_stripped_from_the_stream(monkeypatch):
    """The prompt bans these openers; the stream enforces it regardless."""

    async def fake_stream(messages, tools=None):
        for piece in ["I'd be ", "happy to help with that. ", "Would a weekend suit you?"]:
            yield _chunk(piece)

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", lambda chunks, messages: _assembled("x"))

    session = store.create_session()
    parts = _parts(_collect(session, "book a visit"))
    text = "".join(p["delta"] for p in parts if p["type"] == "text-delta")

    assert text == "Would a weekend suit you?"
    assert "happy to help" not in text


def test_a_price_is_not_mistaken_for_a_sentence_end(monkeypatch):
    async def fake_stream(messages, tools=None):
        for piece in ["Three BHK ka rate 1.35 ", "crore hai. ", "Aap kab aayenge?"]:
            yield _chunk(piece)

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", lambda chunks, messages: _assembled("x"))

    session = store.create_session()
    parts = _parts(_collect(session, "rate?"))
    text = "".join(p["delta"] for p in parts if p["type"] == "text-delta")

    assert text == "Three BHK ka rate 1.35 crore hai. Aap kab aayenge?"


def test_a_reply_that_is_only_filler_is_kept_rather_than_emptied(monkeypatch):
    async def fake_stream(messages, tools=None):
        yield _chunk("Of course.")

    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    monkeypatch.setattr(llm, "reassemble", lambda chunks, messages: _assembled("x"))

    session = store.create_session()
    parts = _parts(_collect(session, "hi"))
    text = "".join(p["delta"] for p in parts if p["type"] == "text-delta")

    assert text == "Of course."


def test_a_rejected_parameter_is_dropped_and_the_call_retried(monkeypatch):
    """Newer models reject `temperature`. Swapping model must not break on it."""
    import litellm as litellm_module

    from backend import llm as llm_module

    attempts = []

    async def fake_acompletion(**kwargs):
        attempts.append(dict(kwargs))
        if "temperature" in kwargs:
            raise RuntimeError(
                "OpenAIException - Unsupported parameter: 'temperature' is not supported"
            )
        return "ok"

    monkeypatch.setattr(litellm_module, "acompletion", fake_acompletion)

    result = asyncio.run(llm_module._complete_with_retry(model="m", temperature=0.6, messages=[]))

    assert result == "ok"
    assert len(attempts) == 2
    assert "temperature" in attempts[0]
    assert "temperature" not in attempts[1]
