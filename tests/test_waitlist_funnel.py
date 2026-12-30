"""What happened to the boats that joined the waiting list.

A waiting list that fills and never empties is a list of people the marina disappointed quietly. The
funnel counts what became of each entry, so the office can see whether the list converts.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.waitlist_funnel import build_funnel_report
from sliphaven.periods import DateRange
from tests import factories

WINDOW = DateRange(date(2020, 1, 1), date(2030, 1, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _entry(connection: sqlite3.Connection, clock, yard: dict[str, object]) -> object:  # type: ignore[no-untyped-def]
    from sliphaven.spec.enums import BerthClass
    from sliphaven.store.repositories.waitlist import WaitlistRepository

    return WaitlistRepository(connection, clock).add(
        owner_id=yard["owner"].id,  # type: ignore[attr-defined]
        vessel_id=yard["vessel"].id,  # type: ignore[attr-defined]
        berth_class=BerthClass.MEDIUM,
        min_length_mm=0,
        requested_from=date(2026, 5, 1),
        priority=0,
        actor="ops",
    )


def test_an_empty_list_converts_to_nothing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_funnel_report(connection, clock, WINDOW)
    assert found.funnel.waiting == 0
    assert found.funnel.conversion == Decimal(0)
    assert found.by_class == ()


def test_an_entry_that_is_offered_is_counted(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import WaitlistStatus
    from sliphaven.store.repositories.waitlist import WaitlistRepository

    entry = _entry(connection, clock, yard)
    WaitlistRepository(connection, clock).set_status(
        entry.id,
        WaitlistStatus.OFFERED,
        actor="ops",  # type: ignore[attr-defined]
    )
    found = build_funnel_report(connection, clock, WINDOW)
    assert found.offered_in_period == 1
    assert found.placed_in_period == 0
    # An offered entry has left the waiting list; it is only waiting again if the offer expires.
    assert found.funnel.waiting == 0


def test_a_placed_entry_counts_towards_the_conversion(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import WaitlistStatus
    from sliphaven.store.repositories.waitlist import WaitlistRepository

    entry = _entry(connection, clock, yard)
    WaitlistRepository(connection, clock).set_status(
        entry.id,
        WaitlistStatus.PLACED,
        actor="ops",  # type: ignore[attr-defined]
    )
    found = build_funnel_report(connection, clock, WINDOW)
    assert found.placed_in_period == 1
    assert found.funnel.placed == 1
    assert found.funnel.conversion == Decimal("1.000")


def test_a_withdrawal_counts_against_the_conversion(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import WaitlistStatus
    from sliphaven.store.repositories.waitlist import WaitlistRepository

    entry = _entry(connection, clock, yard)
    WaitlistRepository(connection, clock).set_status(
        entry.id,
        WaitlistStatus.WITHDRAWN,
        actor="ops",  # type: ignore[attr-defined]
    )
    found = build_funnel_report(connection, clock, WINDOW)
    assert found.withdrawn_in_period == 1
    assert found.funnel.conversion == Decimal(0)


def test_the_command_reads_the_funnel(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(
        ["report", "waitlist-funnel", "--from", "2020-01-01", "--to", "2030-01-01"],
        db=cli_yard["db"],
    )[1]
    assert payload["waiting"] >= 0
    assert 0 <= float(payload["conversion"]) <= 1
