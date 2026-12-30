"""The work that fell through the cracks."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.reports.stale import build_stale_report
from sliphaven.periods import DateRange
from sliphaven.spec.enums import WaitlistStatus
from sliphaven.store.repositories.waitlist import WaitlistRepository
from tests import factories
from tests.scenarios import open_stay

TODAY = date(2026, 7, 1)


@pytest.fixture()
def test_a_draft_whose_start_passed_is_named(plain_yard):
    connection, clock, ids = plain_yard
    factories.make_yard_contract(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 6, 1), date(2026, 10, 1)),
        status=factories.ContractStatus.DRAFT,
    )
    report = build_stale_report(connection, TODAY)
    assert [item.kind for item in report.items] == ["contract"]
    assert report.of_kind("contract")[0].days_since(TODAY) == 30


def test_a_booking_whose_arrival_passed_is_named(plain_yard):
    connection, clock, ids = plain_yard
    open_stay(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 6, 20), date(2026, 6, 24)),
        plan=ids["plan"],
    )
    report = build_stale_report(connection, TODAY)
    assert len(report.of_kind("stay")) == 1
    assert "never checked in" in report.of_kind("stay")[0].detail


def _an_offered_entry(connection, clock, ids) -> None:  # type: ignore[no-untyped-def]
    """A waitlist entry the office has offered, made on the clock's day."""
    entry = WaitlistRepository(connection, clock).add(
        vessel_id=ids["vessel"].id,
        owner_id=ids["owner"].id,
        berth_class=factories.BerthClass.MEDIUM,
        min_length_mm=0,
        requested_from=date(2026, 6, 1),
        priority=0,
        actor="ops",
    )
    WaitlistRepository(connection, clock).set_status(entry.id, WaitlistStatus.OFFERED, actor="ops")


@pytest.mark.parametrize(
    ("checked_on", "named"),
    [
        # The offer was made on the clock's day (2026-05-01), so three days later
        # it is still inside the marina's seven-day window.
        (date(2026, 5, 3), False),
        (TODAY, True),
    ],
    ids=["inside the window", "past the window"],
)
def test_an_offer_is_named_only_once_its_window_has_passed(plain_yard, checked_on, named):
    connection, clock, ids = plain_yard
    _an_offered_entry(connection, clock, ids)
    report = build_stale_report(connection, checked_on, offer_days=7)
    assert (len(report.of_kind("offer")) == 1) is named


def test_an_empty_marina_has_nothing_stale(plain_yard):
    connection, _, _ = plain_yard
    report = build_stale_report(connection, TODAY)
    assert report.count == 0
    assert report.oldest is None
