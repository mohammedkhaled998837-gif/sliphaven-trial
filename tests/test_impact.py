"""What a proposed closure would disturb."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.impact import preview_closure
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.stays import StayRepository
from tests import factories
from tests.scenarios import open_stay

WINDOW = DateRange(date(2026, 6, 1), date(2026, 7, 1))


def test_a_dock_closure_lists_every_claim_on_it(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 6, 1), date(2026, 9, 1)),
    )
    open_stay(
        connection,
        clock,
        yard,
        berth=yard["other"],
        period=DateRange(date(2026, 6, 10), date(2026, 6, 14)),
    )
    impact = preview_closure(
        connection,
        clock,
        period=WINDOW,
        dock_id=yard["dock"].id,  # type: ignore[attr-defined]
    )
    assert [claim.kind for claim in impact.claims] == ["contract", "stay"]
    assert impact.afloat == ()


def _impact_with_a_stay(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    status: StayStatus,
) -> tuple[object, str]:  # type: ignore[no-untyped-def]
    """One stay on the fixture berth in that state, and what closing it would hit."""
    stay = open_stay(connection, clock, yard, period=DateRange(date(2026, 6, 1), date(2026, 6, 8)))
    StayRepository(connection, clock).set_status(stay.id, status, actor="ops")
    impact = preview_closure(
        connection,
        clock,
        period=WINDOW,
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
    )
    return impact, stay.id


def test_a_boat_afloat_is_flagged(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    impact, stay_id = _impact_with_a_stay(connection, clock, yard, StayStatus.CHECKED_IN)
    assert len(impact.afloat) == 1  # type: ignore[attr-defined]
    assert impact.afloat[0].reference == stay_id  # type: ignore[attr-defined]


def test_cancelled_claims_are_not_disturbed(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    impact, _ = _impact_with_a_stay(connection, clock, yard, StayStatus.CANCELLED)
    assert impact.claims == ()  # type: ignore[attr-defined]


def test_a_preview_needs_exactly_one_scope(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    with pytest.raises(ValidationError, match="exactly one berth or one dock"):
        preview_closure(connection, clock, period=WINDOW)
    with pytest.raises(ValidationError, match="exactly one berth or one dock"):
        preview_closure(
            connection,
            clock,
            period=WINDOW,
            berth_id=yard["berth"].id,  # type: ignore[attr-defined]
            dock_id=yard["dock"].id,  # type: ignore[attr-defined]
        )
