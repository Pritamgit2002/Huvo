"""Every schema that crosses a boundary - HTTP, tool call, or LLM output.

Tool argument models do double duty: their JSON Schema is what we advertise to
the model, and the same model validates whatever comes back. One definition,
so the contract and the validation can never drift apart.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# Domain enums
# --------------------------------------------------------------------------

class Configuration(str, Enum):
    TWO_BHK = "2BHK"
    THREE_BHK = "3BHK"


class ConversationMode(str, Enum):
    """Same agent and same prompt; only the delivery channel differs."""

    CHAT = "chat"
    VOICE = "voice"


class BookingStatus(str, Enum):
    CONFIRMED = "confirmed"
    FAILED = "failed"
    PENDING_TEAM_CONFIRMATION = "pending_team_confirmation"
    DECLINED = "declined"
    NOT_DISCUSSED = "not_discussed"


# --------------------------------------------------------------------------
# Tool arguments - these become the JSON Schema sent to the model
# --------------------------------------------------------------------------

class BookSiteVisitArgs(BaseModel):
    """Book a site visit for the customer at Northstar One."""

    full_name: str = Field(description="Customer's full name as they gave it.")
    phone: str = Field(description="Customer's contact number, digits only.")
    preferred_date: str = Field(
        description="Visit date resolved to an absolute date in YYYY-MM-DD format."
    )
    preferred_time: str = Field(
        description="Visit time in 24-hour HH:MM format, e.g. 11:00 or 16:30."
    )
    configuration: Configuration = Field(
        description="Which configuration the customer wants to see."
    )


class EscalateToHumanArgs(BaseModel):
    """Hand this lead over to a human member of the sales team."""

    reason: str = Field(description="Short reason for the handover.")
    summary: str = Field(
        description="Two lines summarising the conversation so the sales team can pick it up."
    )


class SetDoNotContactArgs(BaseModel):
    """Record that the customer does not want to be contacted again."""

    reason: str = Field(description="What the customer said, in a few words.")


class FlagUnhandledArgs(BaseModel):
    """Silent bookkeeping: record that a customer question could not be answered."""

    kind: Literal["unknown_fact", "off_topic"] = Field(
        description=(
            "'unknown_fact' for a real-estate question outside your KNOWN FACTS. "
            "'off_topic' for something unrelated to Northstar One."
        )
    )
    detail: str = Field(description="The question or topic, in a few words.")


# --------------------------------------------------------------------------
# Tool results
# --------------------------------------------------------------------------

class AlternativeSlot(BaseModel):
    date: str
    time: str
    label: str


class BookingResult(BaseModel):
    ok: bool
    status: BookingStatus
    booking_reference: str | None = None
    date: str | None = None
    time: str | None = None
    configuration: Configuration | None = None
    reason: str | None = None
    alternative_slots: list[AlternativeSlot] = Field(default_factory=list)


class SimpleToolResult(BaseModel):
    ok: bool
    message: str


class TranscriptionResult(BaseModel):
    text: str
    language: str | None = None
    duration_seconds: float | None = None


# --------------------------------------------------------------------------
# Session state
# --------------------------------------------------------------------------

class LeadState(BaseModel):
    """What the agent has learned so far. Fed back into the prompt each turn and
    surfaced in the UI so that 'memory' is visible rather than merely claimed."""

    name: str | None = None
    phone: str | None = None
    configuration: Configuration | None = None
    budget_raw: str | None = None
    purpose: str | None = None
    timeline: str | None = None
    location: str | None = None
    language: str = "english"

    booking_status: BookingStatus = BookingStatus.NOT_DISCUSSED
    booking_reference: str | None = None
    booking_date: str | None = None
    booking_time: str | None = None
    booking_attempts: int = 0

    escalated: bool = False
    escalation_reason: str | None = None
    do_not_contact: bool = False
    unknown_question_count: int = 0
    off_topic_count: int = 0

    def summary_line(self) -> str:
        """Compact 'known so far' line injected into the system prompt each turn."""
        bits: list[str] = []
        if self.name:
            bits.append(f"name={self.name}")
        if self.phone:
            bits.append(f"phone={self.phone}")
        if self.configuration:
            bits.append(f"configuration={self.configuration.value}")
        if self.budget_raw:
            bits.append(f"budget={self.budget_raw}")
        if self.purpose:
            bits.append(f"purpose={self.purpose}")
        if self.timeline:
            bits.append(f"timeline={self.timeline}")
        if self.location:
            bits.append(f"based_in={self.location}")
        if self.booking_status != BookingStatus.NOT_DISCUSSED:
            bits.append(f"site_visit={self.booking_status.value}")
        if self.booking_reference:
            bits.append(f"booking_ref={self.booking_reference}")
        return ", ".join(bits) if bits else "nothing yet"


class Turn(BaseModel):
    role: Literal["user", "assistant", "tool"]
    content: str
    tool_name: str | None = None
    at: datetime = Field(default_factory=_now)


class Session(BaseModel):
    id: str
    created_at: datetime = Field(default_factory=_now)
    # Raw provider-format messages, kept verbatim so tool_call ids stay intact.
    messages: list[dict[str, Any]] = Field(default_factory=list)
    transcript: list[Turn] = Field(default_factory=list)
    state: LeadState = Field(default_factory=LeadState)
    mode: ConversationMode = ConversationMode.CHAT
    ended: bool = False


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class ChatRequest(BaseModel):
    session_id: str
    message: str
    mode: ConversationMode = ConversationMode.CHAT


class SpeakRequest(BaseModel):
    text: str


class SessionResponse(BaseModel):
    session_id: str
    state: LeadState
    transcript: list[Turn]
    mode: ConversationMode
    ended: bool


# --------------------------------------------------------------------------
# Analytics - mirrors prompts/analytics_prompt.md
# --------------------------------------------------------------------------

class AnalyticsLead(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    current_location: str | None = None


class AnalyticsConversation(BaseModel):
    language_used: Literal["english", "hindi", "hinglish", "mixed"] = "english"
    total_customer_turns: int = 0
    customer_sentiment: Literal["positive", "neutral", "negative"] = "neutral"
    engagement_quality: Literal["high", "medium", "low"] = "low"


class AnalyticsRequirement(BaseModel):
    configuration_interest: Literal["2BHK", "3BHK", "both", "undecided", "unknown"] = "unknown"
    purpose: Literal["end_use", "investment", "unknown"] = "unknown"
    budget_min_inr: int | None = None
    budget_max_inr: int | None = None
    budget_raw: str | None = None
    budget_fits_project: Literal["yes", "no", "borderline", "unknown"] = "unknown"
    purchase_timeline: Literal[
        "immediate", "1_to_3_months", "3_to_6_months", "6_months_plus", "exploring", "unknown"
    ] = "unknown"
    financing: Literal["loan", "self_funded", "unknown"] = "unknown"


class AnalyticsQualification(BaseModel):
    status: Literal["qualified", "partially_qualified", "unqualified", "not_assessed"] = "not_assessed"
    interest_level: Literal["hot", "warm", "cold", "not_interested"] = "cold"
    interest_score: int = Field(default=0, ge=0, le=100)
    reasoning: str = ""


class AnalyticsSiteVisit(BaseModel):
    status: Literal[
        "confirmed", "failed", "pending_team_confirmation", "declined", "not_discussed"
    ] = "not_discussed"
    scheduled_date: str | None = None
    scheduled_time: str | None = None
    booking_reference: str | None = None
    failure_reason: str | None = None


class AnalyticsFollowUp(BaseModel):
    required: bool = False
    reason: str | None = None
    preferred_time: str | None = None
    preferred_channel: Literal["call", "whatsapp", "email", "chat", "unknown"] = "unknown"


class AnalyticsEscalation(BaseModel):
    required: bool = False
    reason: str | None = None


class AnalyticsDoNotContact(BaseModel):
    flag: bool = False
    reason: str | None = None


class AnalyticsReport(BaseModel):
    lead: AnalyticsLead = Field(default_factory=AnalyticsLead)
    conversation: AnalyticsConversation = Field(default_factory=AnalyticsConversation)
    requirement: AnalyticsRequirement = Field(default_factory=AnalyticsRequirement)
    qualification: AnalyticsQualification = Field(default_factory=AnalyticsQualification)
    site_visit: AnalyticsSiteVisit = Field(default_factory=AnalyticsSiteVisit)
    objections_raised: list[str] = Field(default_factory=list)
    unanswered_questions: list[str] = Field(default_factory=list)
    follow_up: AnalyticsFollowUp = Field(default_factory=AnalyticsFollowUp)
    escalation: AnalyticsEscalation = Field(default_factory=AnalyticsEscalation)
    do_not_contact: AnalyticsDoNotContact = Field(default_factory=AnalyticsDoNotContact)
    outcome: Literal[
        "site_visit_booked",
        "follow_up_scheduled",
        "escalated_to_human",
        "not_interested",
        "opted_out",
        "dropped_off",
    ] = "dropped_off"
    summary: str = ""
    next_best_action: str = ""
