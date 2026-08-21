"""Tool definitions and dispatch.

The JSON Schema advertised to the model is generated from the same Pydantic
models that validate the arguments coming back, so the two cannot drift.

Schemas are flattened ($defs/$ref inlined) because provider schema support
varies - OpenAI accepts references, Gemini and some others are stricter. Since
the point of this project is that any model can be dropped in, we emit the
lowest common denominator.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from . import booking, store
from .models import (
    BookingStatus,
    BookSiteVisitArgs,
    EscalateToHumanArgs,
    FlagUnhandledArgs,
    Session,
    SetDoNotContactArgs,
    SimpleToolResult,
)

BOOK_SITE_VISIT = "book_site_visit"
ESCALATE_TO_HUMAN = "escalate_to_human"
SET_DO_NOT_CONTACT = "set_do_not_contact"
FLAG_UNHANDLED = "flag_unhandled"

_ARG_MODELS = {
    BOOK_SITE_VISIT: BookSiteVisitArgs,
    ESCALATE_TO_HUMAN: EscalateToHumanArgs,
    SET_DO_NOT_CONTACT: SetDoNotContactArgs,
    FLAG_UNHANDLED: FlagUnhandledArgs,
}


def _inline_refs(node: Any, defs: dict[str, Any]) -> Any:
    """Recursively replace {"$ref": "#/$defs/X"} with the definition itself."""
    if isinstance(node, dict):
        if "$ref" in node:
            key = node["$ref"].rsplit("/", 1)[-1]
            resolved = _inline_refs(defs.get(key, {}), defs)
            extras = {k: v for k, v in node.items() if k != "$ref"}
            return {**resolved, **extras}
        return {k: _inline_refs(v, defs) for k, v in node.items() if k != "$defs"}
    if isinstance(node, list):
        return [_inline_refs(item, defs) for item in node]
    return node


def _schema_for(model: type) -> dict[str, Any]:
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})
    flat = _inline_refs(schema, defs)
    flat.pop("title", None)
    return flat


def tool_definitions() -> list[dict[str, Any]]:
    """OpenAI-format tool definitions, normalised across providers by LiteLLM."""
    definitions = []
    for name, model in _ARG_MODELS.items():
        schema = _schema_for(model)
        definitions.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": (model.__doc__ or "").strip(),
                    "parameters": schema,
                },
            }
        )
    return definitions


def dispatch(session: Session, name: str, raw_arguments: str) -> dict[str, Any]:
    """Run a tool and fold its effects into session state.

    Bad arguments are returned to the model as a readable tool result rather
    than raised, so a malformed call becomes a retry instead of a 500.
    """
    model = _ARG_MODELS.get(name)
    if model is None:
        return {"ok": False, "error": f"Unknown tool '{name}'."}

    try:
        parsed = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError:
        return {"ok": False, "error": "Arguments were not valid JSON. Please call the tool again."}

    try:
        args = model.model_validate(parsed)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return {"ok": False, "error": f"Invalid arguments - {problems}. Please call the tool again."}

    if name == BOOK_SITE_VISIT:
        return _do_booking(session, args)
    if name == ESCALATE_TO_HUMAN:
        return _do_escalation(session, args)
    if name == FLAG_UNHANDLED:
        return _do_flag_unhandled(session, args)
    return _do_do_not_contact(session, args)


def _do_booking(session: Session, args: BookSiteVisitArgs) -> dict[str, Any]:
    state = session.state
    state.booking_attempts += 1
    result = booking.book(
        full_name=args.full_name,
        phone=args.phone,
        preferred_date=args.preferred_date,
        preferred_time=args.preferred_time,
        configuration=args.configuration,
    )

    state.name = args.full_name or state.name
    state.phone = args.phone or state.phone
    state.configuration = args.configuration

    if result.ok:
        state.booking_status = BookingStatus.CONFIRMED
        state.booking_reference = result.booking_reference
        state.booking_date = result.date
        state.booking_time = result.time
    else:
        state.booking_status = BookingStatus.FAILED
        # After two failed attempts the prompt tells the agent to stop retrying
        # and hand over. Reflect that in state so the UI and analytics agree.
        if state.booking_attempts >= 2:
            state.booking_status = BookingStatus.PENDING_TEAM_CONFIRMATION

    store.append_turn(
        session,
        "tool",
        f"book_site_visit -> {result.status.value}"
        + (f" ({result.reason})" if result.reason else ""),
        tool_name=BOOK_SITE_VISIT,
    )
    payload = result.model_dump(mode="json", exclude_none=True)
    if not result.ok and state.booking_attempts >= 2:
        payload["guidance"] = (
            "This is the second failure. Do not retry booking. Tell the customer the team "
            "will confirm the slot and call them back, then escalate."
        )
    return payload


def _do_escalation(session: Session, args: EscalateToHumanArgs) -> dict[str, Any]:
    session.state.escalated = True
    session.state.escalation_reason = args.reason
    store.append_turn(
        session, "tool", f"escalate_to_human -> {args.reason}", tool_name=ESCALATE_TO_HUMAN
    )
    return SimpleToolResult(
        ok=True,
        message="Lead handed to the sales team. Tell the customer they will be contacted with exact details.",
    ).model_dump()


def _do_flag_unhandled(session: Session, args: FlagUnhandledArgs) -> dict[str, Any]:
    state = session.state
    if args.kind == "unknown_fact":
        state.unknown_question_count += 1
    else:
        state.off_topic_count += 1
    store.append_turn(
        session, "tool", f"flag_unhandled -> {args.kind}: {args.detail}", tool_name=FLAG_UNHANDLED
    )
    return SimpleToolResult(ok=True, message="Noted.").model_dump()


def _do_do_not_contact(session: Session, args: SetDoNotContactArgs) -> dict[str, Any]:
    session.state.do_not_contact = True
    session.state.escalated = False
    store.append_turn(
        session, "tool", f"set_do_not_contact -> {args.reason}", tool_name=SET_DO_NOT_CONTACT
    )
    return SimpleToolResult(
        ok=True,
        message=(
            "Contact preference recorded. Confirm removal in one short line, apologise once, "
            "and end the conversation. Do not mention the project again."
        ),
    ).model_dump()
