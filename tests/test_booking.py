"""Deterministic tests for the booking simulator. No LLM, no network."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend import booking
from backend.config import get_settings
from backend.models import BookingStatus, Configuration


def next_weekday(weekday: int) -> date:
    day = date.today() + timedelta(days=1)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day


@pytest.fixture(autouse=True)
def clean():
    booking.reset()
    yield
    booking.reset()


def book(day: date, time: str = "11:00"):
    return booking.book("Rahul Sharma", "9876543210", day.isoformat(), time, Configuration.THREE_BHK)


def test_valid_slot_is_confirmed_with_a_reference():
    result = book(next_weekday(2))  # Wednesday
    assert result.ok
    assert result.status is BookingStatus.CONFIRMED
    assert result.booking_reference and result.booking_reference.startswith("NS-")


def test_past_dates_are_rejected():
    result = book(date.today() - timedelta(days=1))
    assert not result.ok
    assert "passed" in result.reason


def test_site_is_closed_on_mondays():
    result = book(next_weekday(0))
    assert not result.ok
    assert "Monday" in result.reason


def test_sunday_mornings_are_blocked():
    result = book(next_weekday(6), "10:00")
    assert not result.ok


def test_out_of_hours_is_rejected():
    result = book(next_weekday(2), "13:00")
    assert not result.ok
    assert "10 AM" in result.reason


def test_malformed_input_is_rejected_not_raised():
    result = booking.book("A", "9", "next saturday", "11am", Configuration.TWO_BHK)
    assert not result.ok
    assert "YYYY-MM-DD" in result.reason


def test_too_far_ahead_is_rejected():
    result = book(date.today() + timedelta(days=45))
    assert not result.ok
    assert "30 days" in result.reason


def test_the_same_slot_cannot_be_booked_twice():
    day = next_weekday(2)
    assert book(day).ok
    second = book(day)
    assert not second.ok
    assert "taken" in second.reason


def test_every_failure_offers_alternatives():
    """The prompt tells the agent to offer alternatives, so the tool must supply them."""
    for result in (
        book(next_weekday(0)),
        book(next_weekday(2), "13:00"),
        book(date.today() - timedelta(days=1)),
    ):
        assert not result.ok
        assert 1 <= len(result.alternative_slots) <= 3
        for slot in result.alternative_slots:
            assert slot.label and slot.date and slot.time


def test_alternatives_are_themselves_bookable():
    failed = book(next_weekday(0))
    slot = failed.alternative_slots[0]
    retry = booking.book("A", "9", slot.date, slot.time, Configuration.TWO_BHK)
    assert retry.ok


def test_force_failure_flag_always_fails(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "force_booking_failure", True)
    result = book(next_weekday(2))
    assert not result.ok
    assert "temporarily unavailable" in result.reason
    assert result.alternative_slots
