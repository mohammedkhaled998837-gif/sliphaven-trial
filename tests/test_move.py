"""Moving a boat between berths: fit, availability and the record itself."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.move import move_contract, move_stay
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.stays import StayRepository
from tests import factories

JUNE = DateRange(date(2026, 6, 1), date(2026, 6, 10))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    # The yard's own berth is parked out of the way; this suite builds its own three.
    stack = factories.make_yard(connection, clock, berth_code="Z0", beam_mm=3600)
    marina, first_dock = stack["marina"], stack["dock"]
    second_dock = DockRepository(connection, clock).create(
        marina_id=marina.id, code="B", name="South walkway", actor="ops"
    )
    home = factories.make_berth(connection, clock, first_dock, code="A1", beam_mm=5000)
    narrow = factories.make_berth(connection, clock, first_dock, code="A2", beam_mm=3600)
    spare = factories.make_berth(connection, clock, second_dock, code="B1", beam_mm=5000)
    owner, vessel, plan = stack["owner"], stack["vessel"], stack["plan"]
    stay = StayRepository(connection, clock).create(
        owner_id=owner.id,
        vessel_id=vessel.id,
        berth_id=home.id,
        period=JUNE,
        rate_plan_id=plan.id,
        liveaboard=False,
        actor="ops",
    )
    return {
        "home": home,
        "narrow": narrow,
        "spare": spare,
        "owner": owner,
        "vessel": vessel,
        "plan": plan,
        "stay": stay,
    }


def test_a_stay_moves_to_a_berth_that_fits(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    moved = move_stay(
        connection,
        clock,
        yard["stay"].id,
        yard["spare"].id,  # type: ignore[attr-defined]
        FitPolicy(),
        actor="ops",
    )
    assert moved.berth_id == yard["spare"].id  # type: ignore[attr-defined]
    assert StayRepository(connection, clock).get(moved.id).berth_id == moved.berth_id


@pytest.mark.parametrize(
    ("berth_key", "expected", "findings"),
    [
        ("home", ValidationError, None),
        ("narrow", RuleViolation, ["too_wide"]),
    ],
    ids=["already on that berth", "too wide for that berth"],
)
def test_a_move_the_berth_cannot_take_is_refused(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    berth_key: str,
    expected: type[Exception],
    findings: list[str] | None,
) -> None:
    with pytest.raises(expected) as caught:
        move_stay(
            connection,
            clock,
            yard["stay"].id,  # type: ignore[attr-defined]
            yard[berth_key].id,  # type: ignore[attr-defined]
            FitPolicy(),
            actor="ops",
        )
    if findings is not None:
        assert caught.value.details["findings"] == findings  # type: ignore[attr-defined]


def test_a_berth_taken_by_another_boat_is_refused(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    other_owner = factories.make_owner(connection, clock, name="B. Owner")
    other_vessel = factories.make_vessel(
        connection, clock, other_owner, name="Other", registration="US-9"
    )
    StayRepository(connection, clock).create(
        owner_id=other_owner.id,
        vessel_id=other_vessel.id,
        berth_id=yard["spare"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 6, 5), date(2026, 6, 20)),
        rate_plan_id=yard["plan"].id,
        liveaboard=False,
        actor="ops",  # type: ignore[attr-defined]
    )
    with pytest.raises(RuleViolation):
        move_stay(
            connection,
            clock,
            yard["stay"].id,
            yard["spare"].id,  # type: ignore[attr-defined]
            FitPolicy(),
            actor="ops",
        )


def test_a_closed_berth_is_refused(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    ClosureRepository(connection, clock).create(
        berth_id=yard["spare"].id,
        period=JUNE,
        reason="Piles",
        actor="ops",  # type: ignore[attr-defined]
    )
    with pytest.raises(RuleViolation):
        move_stay(
            connection,
            clock,
            yard["stay"].id,
            yard["spare"].id,  # type: ignore[attr-defined]
            FitPolicy(),
            actor="ops",
        )


def test_a_contract_moves_the_same_way(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["home"],
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    moved = move_contract(
        connection,
        clock,
        contract.id,
        yard["spare"].id,
        FitPolicy(),
        actor="ops",  # type: ignore[attr-defined]
    )
    assert moved.berth_id == yard["spare"].id  # type: ignore[attr-defined]


def test_a_stay_that_has_left_cannot_move(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stays = StayRepository(connection, clock)
    stays.set_status(yard["stay"].id, StayStatus.CHECKED_IN, actor="ops")  # type: ignore[attr-defined]
    stays.check_out(yard["stay"].id, date(2026, 6, 10), actor="ops")  # type: ignore[attr-defined]
    with pytest.raises(RuleViolation):
        move_stay(
            connection,
            clock,
            yard["stay"].id,
            yard["spare"].id,
            FitPolicy(),
            actor="ops",  # type: ignore[attr-defined]
        )
