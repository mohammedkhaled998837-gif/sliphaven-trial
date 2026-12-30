"""One berth's seasons, oldest first.

A berth is what the marina actually prices and sells, so its history is what a re-pricing argument
is made of: who had it, what they were charged, what they paid and whether the boat came back.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.berth_history import build_berth_history
from sliphaven.periods import DateRange
from sliphaven.spec.enums import Season, VesselType
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_a_berth_that_was_never_let_has_no_seasons(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_berth_history(connection, clock, yard["berth"].id)  # type: ignore[attr-defined]
    assert found.seasons == ()
    assert found.billed.is_zero
    assert found.owners == ()
    assert found.berth.code == yard["berth"].code  # type: ignore[attr-defined]


def test_each_contract_on_the_berth_is_a_season_oldest_first(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    for period in (
        DateRange(date(2025, 5, 1), date(2025, 11, 1)),
        DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    ):
        factories.make_contract(
            connection,
            clock,
            owner=yard["owner"],  # type: ignore[arg-type]
            vessel=yard["vessel"],  # type: ignore[arg-type]
            berth=yard["berth"],  # type: ignore[arg-type]
            plan=yard["plan"],  # type: ignore[arg-type]
            period=period,
        )
    found = build_berth_history(connection, clock, yard["berth"].id)  # type: ignore[attr-defined]
    assert len(found.seasons) == 2
    assert found.seasons[0].starts_on < found.seasons[1].starts_on
    assert all(row.season is Season.SUMMER for row in found.seasons)
    assert found.owners == (yard["owner"].name,)  # type: ignore[attr-defined]


def test_the_money_of_the_berth_adds_up(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.spec.enums import RateUnit

    monthly = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    factories.make_contract(
        connection,
        clock,
        owner=monthly["owner"],  # type: ignore[arg-type]
        vessel=monthly["vessel"],  # type: ignore[arg-type]
        berth=monthly["berth"],  # type: ignore[arg-type]
        plan=monthly["plan"],  # type: ignore[arg-type]
    )
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    found = build_berth_history(connection, clock, monthly["berth"].id)  # type: ignore[attr-defined]
    assert found.billed.cents > 0
    assert found.outstanding == found.billed
    assert found.seasons[0].collected_share == Decimal(0)


def test_a_second_owner_shows_up_in_the_order_they_had_it(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.owners import OwnerRepository
    from sliphaven.store.repositories.vessels import VesselRepository

    owners = OwnerRepository(connection, clock)
    vessels = VesselRepository(connection, clock)
    second_owner = owners.create(name="B. Second", email="b@example.com", actor="ops")
    second_vessel = vessels.create(
        owner_id=second_owner.id,
        name="Second Wind",
        registration="REG-2",
        loa_mm=11_000,
        beam_mm=3_500,
        draft_mm=1_500,
        vessel_type=VesselType.SAIL,
        actor="ops",
    )
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2025, 5, 1), date(2025, 11, 1)),
    )
    factories.make_contract(
        connection,
        clock,
        owner=second_owner,
        vessel=second_vessel,
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    found = build_berth_history(connection, clock, yard["berth"].id)  # type: ignore[attr-defined]
    assert found.owners == (yard["owner"].name, "B. Second")  # type: ignore[attr-defined]


def test_the_command_reads_the_history(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json, ok
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    assert ok(["report", "berth-history", str(cli_yard["berth"])], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(["report", "berth-history", str(cli_yard["berth"])], db=cli_yard["db"])[1]
    assert payload["contracts"] == len(payload["seasons"])
    assert payload["billed_cents"] == sum(row["billed_cents"] for row in payload["seasons"])
