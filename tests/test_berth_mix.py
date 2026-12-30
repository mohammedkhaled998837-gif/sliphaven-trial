"""What a metre of berth earns, class by class.

The dock is priced by size, and the sizes are not priced in proportion to the water they take. The
report has to keep every class in the table even when it earned nothing, because the empty class is
the one that answers the pricing question.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.berth_mix import build_berth_mix
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.spec.enums import RateUnit

    return factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )


def test_every_class_stays_in_the_table_even_with_no_money(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_berth_mix(connection, MAY)
    assert found.rows
    assert found.billed.is_zero
    assert found.metres > 0
    assert {row.berth_class for row in found.rows} >= {BerthClass.MEDIUM}


def test_a_billed_class_earns_per_metre_of_its_own_water(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.invoicing.run import bill_contracts

    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    bill_contracts(connection, clock, period=MAY, actor="ops")
    found = build_berth_mix(connection, MAY)
    medium = next(row for row in found.rows if row.berth_class is BerthClass.MEDIUM)
    assert medium.billed.cents > 0
    assert medium.invoices == 1
    assert medium.metres == Decimal("12.0")
    assert medium.per_metre == type(medium.per_metre)(
        int(Decimal(medium.billed.cents) / medium.metres)
    )


def test_the_yard_total_is_the_classes_added_up(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.domain.invoicing.run import bill_contracts

    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    bill_contracts(connection, clock, period=MAY, actor="ops")
    found = build_berth_mix(connection, MAY)
    assert found.billed.cents == sum(row.billed.cents for row in found.rows)
    assert found.metres == sum((row.metres for row in found.rows), start=Decimal(0))
    assert found.per_metre.cents <= found.billed.cents


def test_a_month_with_no_invoice_earns_nothing_per_metre(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_berth_mix(connection, DateRange(date(2027, 1, 1), date(2027, 2, 1)))
    assert found.billed.is_zero
    assert found.per_metre.is_zero
    assert all(row.per_metre.is_zero for row in found.rows)


def test_the_command_reads_the_mix(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "berth-mix", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["billed_cents"] == sum(row["billed_cents"] for row in payload["classes"])
    for row in payload["classes"]:
        assert Decimal(row["metres"]) > 0
        assert row["per_metre_cents"] >= 0
