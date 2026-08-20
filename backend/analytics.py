"""Post-conversation analytics.

Runs once, after the conversation ends, as a separate non-streaming call. Kept
apart from the agent deliberately: the agent is tuned for talking and should
never be thinking about JSON mid-conversation, and the extractor should never be
trying to be persuasive.
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from . import llm
from .config import load_prompt
from .models import AnalyticsReport, Session


def _render_transcript(session: Session) -> str:
    lines = []
    for turn in session.transcript:
        if turn.role == "tool":
            lines.append(f"[TOOL] {turn.content}")
        else:
            speaker = "CUSTOMER" if turn.role == "user" else "AGENT"
            lines.append(f"{speaker}: {turn.content}")

    state = session.state
    facts = [
        f"booking_status={state.booking_status.value}",
        f"booking_reference={state.booking_reference}",
        f"booking_date={state.booking_date}",
        f"booking_time={state.booking_time}",
        f"booking_attempts={state.booking_attempts}",
        f"escalated={state.escalated}",
        f"do_not_contact={state.do_not_contact}",
    ]
    return (
        "TRANSCRIPT\n"
        + "\n".join(lines)
        + "\n\nTOOL LOG / SYSTEM STATE (authoritative - trust this over what the agent said)\n"
        + "\n".join(facts)
    )


async def analyse(session: Session) -> AnalyticsReport:
    """Extract a structured lead record, with one repair attempt on bad JSON."""
    prompt = load_prompt("analytics_prompt.md")
    content = _render_transcript(session)

    raw = await llm.complete_json(prompt, content)
    try:
        return AnalyticsReport.model_validate(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as first_error:
        repair = (
            f"{content}\n\nYour previous response was rejected: {first_error}\n"
            "Return only a JSON object that matches the schema exactly."
        )
        raw = await llm.complete_json(prompt, repair)
        try:
            return AnalyticsReport.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError):
            # Never 500 on analytics - fall back to what the system already knows
            # for certain from the tool log.
            return _fallback(session)


def _fallback(session: Session) -> AnalyticsReport:
    report = AnalyticsReport()
    state = session.state
    report.lead.name = state.name
    report.lead.phone = state.phone
    report.site_visit.status = state.booking_status.value  # type: ignore[assignment]
    report.site_visit.booking_reference = state.booking_reference
    report.site_visit.scheduled_date = state.booking_date
    report.site_visit.scheduled_time = state.booking_time
    report.do_not_contact.flag = state.do_not_contact
    report.escalation.required = state.escalated
    report.summary = "Automatic extraction failed; this record is from system state only."
    report.next_best_action = "Review the transcript manually."
    return report
