"""What the marina holds against what it is owed, owner by owner.

A deposit is the owner's money and an unpaid invoice is the marina's. Read together they say who the
marina would have to pay if the boat left today and who it would still be chasing.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.exposure import build_exposure_report
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_an_owner_with_nothing_held_or_owed_is_still_listed(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_exposure_report(connection)
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.held.is_zero
    assert row.owed.is_zero
    assert row.net.is_zero
    assert not row.exposed


def test_a_deposit_with_no_debt_is_money_the_marina_holds(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.deposits import take_deposit

    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        deposit=Money.parse("250.00"),
    )
    take_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("250.00"),
        moved_on=date(2026, 5, 1),
        actor="ops",
    )
    found = build_exposure_report(connection)
    assert found.held == Money.parse("250.00")
    assert found.rows[0].net == Money.parse("250.00")
    assert not found.rows[0].exposed


def test_a_debt_bigger_than_the_deposit_is_uncovered(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.spec.enums import RateUnit

    yard = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    found = build_exposure_report(connection)
    assert found.owed.cents > 0
    assert found.exposed == found.rows
    assert found.uncovered == found.owed
    assert found.net.cents < 0


def test_the_totals_add_up_to_the_rows(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_exposure_report(connection)
    assert found.held.cents == sum(row.held.cents for row in found.rows)
    assert found.owed.cents == sum(row.owed.cents for row in found.rows)
    assert found.net == found.held - found.owed


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "exposure"], db=cli_yard["db"])[1]
    assert payload["held_cents"] == sum(row["held_cents"] for row in payload["owners"])
    assert payload["uncovered_cents"] <= payload["owed_cents"]
    exposed = invoke_json(["report", "exposure", "--exposed-only"], db=cli_yard["db"])[1]
    assert all(row["exposed"] for row in exposed["owners"])
