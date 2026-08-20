"""Simulated site-visit booking.

There is no real calendar behind this, but the failure modes are deliberately
deterministic rather than random: the assignment asks us to demonstrate correct
handling of a failed booking, and a failure you cannot reproduce on demand is
useless in a demo.

Failure cases, in the order they are checked:
  1. FORCE_BOOKING_FAILURE=true            - demo switch, always fails
  2. malformed date or time
  3. date in the past, or more than 30 days out
  4. Monday                                 - site closed for weekly maintenance
  5. outside visiting hours
  6. slot already taken (fixed blocks + anything booked this run)
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from .config import get_settings
from .models import AlternativeSlot, BookingResult, BookingStatus, Configuration

VISIT_TIMES = ["10:00", "11:00", "12:00", "15:00", "16:00", "17:00"]
SITE_CLOSED_WEEKDAY = 0  # Monday
MAX_DAYS_AHEAD = 30

# Recurring blocks, keyed by weekday number (Mon=0 ... Sun=6).
STANDING_BLOCKS: dict[int, set[str]] = {
    5: {"16:00"},            # Saturday evening - developer event
    6: {"10:00", "11:00"},   # Sunday mornings - fully booked
}

# Slots booked during this process run, so the same slot cannot go twice.
_BOOKED: set[tuple[str, str]] = set()


def _parse(date_str: str, time_str: str) -> tuple[date, str] | None:
    try:
        parsed_date = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None
    cleaned = time_str.strip()
    try:
        parsed_time = datetime.strptime(cleaned, "%H:%M").time()
    except (ValueError, AttributeError):
        return None
    return parsed_date, parsed_time.strftime("%H:%M")


def _is_free(day: date, time_str: str) -> bool:
    if day.weekday() == SITE_CLOSED_WEEKDAY:
        return False
    if time_str not in VISIT_TIMES:
        return False
    if time_str in STANDING_BLOCKS.get(day.weekday(), set()):
        return False
    return (day.isoformat(), time_str) not in _BOOKED


def _label(day: date, time_str: str) -> str:
    hour, minute = (int(x) for x in time_str.split(":"))
    suffix = "AM" if hour < 12 else "PM"
    display_hour = hour if 1 <= hour <= 12 else abs(hour - 12) or 12
    clock = f"{display_hour}:{minute:02d} {suffix}"
    return f"{day.strftime('%A %d %B')}, {clock}"


def next_available(from_day: date, limit: int = 3) -> list[AlternativeSlot]:
    """First `limit` free slots on or after `from_day`."""
    found: list[AlternativeSlot] = []
    cursor = max(from_day, date.today())
    for _ in range(MAX_DAYS_AHEAD):
        for time_str in VISIT_TIMES:
            if len(found) >= limit:
                return found
            if cursor == date.today() and time_str <= datetime.now().strftime("%H:%M"):
                continue
            if _is_free(cursor, time_str):
                found.append(
                    AlternativeSlot(
                        date=cursor.isoformat(), time=time_str, label=_label(cursor, time_str)
                    )
                )
        cursor += timedelta(days=1)
    return found


def _failure(reason: str, from_day: date | None = None) -> BookingResult:
    return BookingResult(
        ok=False,
        status=BookingStatus.FAILED,
        reason=reason,
        alternative_slots=next_available(from_day or date.today()),
    )


def book(
    full_name: str,
    phone: str,
    preferred_date: str,
    preferred_time: str,
    configuration: Configuration,
) -> BookingResult:
    if get_settings().force_booking_failure:
        return _failure("The booking system is temporarily unavailable.")

    parsed = _parse(preferred_date, preferred_time)
    if parsed is None:
        return _failure(
            "That date or time could not be read. Dates must be YYYY-MM-DD and times HH:MM."
        )
    day, time_str = parsed

    today = date.today()
    if day < today:
        return _failure("That date has already passed.")
    if day > today + timedelta(days=MAX_DAYS_AHEAD):
        return _failure(f"Visits can only be booked up to {MAX_DAYS_AHEAD} days ahead.")
    if day.weekday() == SITE_CLOSED_WEEKDAY:
        return _failure("The site is closed on Mondays for weekly maintenance.", day)
    if time_str not in VISIT_TIMES:
        return _failure("Site visits run between 10 AM and 5 PM, on the hour.", day)
    if not _is_free(day, time_str):
        return _failure("That slot has already been taken.", day)

    _BOOKED.add((day.isoformat(), time_str))
    return BookingResult(
        ok=True,
        status=BookingStatus.CONFIRMED,
        booking_reference=f"NS-{uuid.uuid4().hex[:6].upper()}",
        date=day.isoformat(),
        time=time_str,
        configuration=configuration,
    )


def reset() -> None:
    """Test helper."""
    _BOOKED.clear()
