"""Earnings per berth and arrears per owner, read from the same tables as the ledger."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.invoicing.stay_close import close_stay
from sliphaven.domain.reports.berth_money import build_berth_money
from sliphaven.domain.reports.earnings import arrears_by_owner
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import RateUnit, StayStatus
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.stays import StayRepository
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    stack = factories.make_yard(connection, clock, plan_code="MED-NIGHT")
    second = factories.make_berth(connection, clock, stack["dock"], code="A2")
    monthly = factories.make_plan(
        connection, clock, code="MED-MONTH", unit=RateUnit.MONTH, amount="1240.00"
    )
    return {**stack, "second": second, "monthly": monthly, "nightly": stack["plan"]}


def test_earnings_are_grouped_by_the_berth_the_invoice_belongs_to(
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
        plan=yard["monthly"],  # type: ignore[arg-type]
    )
    bill_contracts(connection, clock, period=MAY, actor="ops")
    rows = build_berth_money(connection, MAY).rows
    paid = [row for row in rows if not row.silent]
    assert [row.berth_code for row in paid] == ["A1"]
    assert paid[0].billed == Money.parse("1240.00")
    assert paid[0].outstanding == Money.parse("1240.00")


def test_a_stay_counts_towards_its_own_berth(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = StayRepository(connection, clock).create(
        owner_id=yard["owner"].id,
        vessel_id=yard["vessel"].id,  # type: ignore[attr-defined]
        berth_id=yard["second"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        rate_plan_id=yard["nightly"].id,
        liveaboard=False,
        actor="ops",  # type: ignore[attr-defined]
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    close_stay(
        connection,
        clock,
        marina_id=yard["marina"].id,
        stay_id=stay.id,  # type: ignore[attr-defined]
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    rows = build_berth_money(connection, MAY).rows
    paid = [row for row in rows if not row.silent]
    assert [row.berth_code for row in paid] == ["A2"]
    assert paid[0].billed == Money.parse("234.00")


def test_arrears_list_the_owner_and_shrink_after_a_payment(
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
        plan=yard["monthly"],  # type: ignore[arg-type]
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    rows = arrears_by_owner(connection)
    assert len(rows) == 1
    assert rows[0].outstanding == Money.parse("1240.00")
    PaymentRepository(connection, clock).record(
        invoice_id=run.created[0].invoice_id or "",
        amount=Money.parse("240.00"),
        method="card",
        received_on=date(2026, 5, 12),
        reference=None,
        actor="ops",
    )
    assert arrears_by_owner(connection)[0].outstanding == Money.parse("1000.00")
