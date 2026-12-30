"""Domain-level starting points shared by the billing and settlement tests.

These build rows through the repositories, so a test starts from a monthly
contract or a three-night stay without repeating the fixture plumbing in every
module that needs one.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import RateUnit, StayStatus
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.stays import StayRepository
from tests import factories

MAY = month_bounds(2026, 5)


def monthly_plan(connection: sqlite3.Connection, clock) -> object:  # type: ignore[no-untyped-def]
    """The monthly summer tariff with the power tiers the marina publishes."""
    return factories.make_plan(
        connection,
        clock,
        code="MED-SUMMER-MONTH",
        unit=RateUnit.MONTH,
        amount="1240.00",
        tiers=[(100_000, 25), (None, 30)],
    )


def open_stay(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    period: DateRange | None = None,
    plan: object | None = None,
    berth: object | None = None,
    liveaboard: bool = False,
    checked_in: bool = False,
):
    """A three-night stay on the fixture's berth, which most of these tests need."""
    record = StayRepository(connection, clock).create(
        owner_id=yard["owner"].id,  # type: ignore[attr-defined]
        vessel_id=yard["vessel"].id,  # type: ignore[attr-defined]
        berth_id=(berth or yard["berth"]).id,  # type: ignore[attr-defined,union-attr]
        period=period or DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        rate_plan_id=(plan or factories.make_plan(connection, clock)).id,  # type: ignore[attr-defined]
        liveaboard=liveaboard,
        actor="ops",
    )
    if checked_in:
        StayRepository(connection, clock).set_status(record.id, StayStatus.CHECKED_IN, actor="ops")
    return record


def monthly_contract(connection: sqlite3.Connection, clock, yard: dict[str, object]):  # type: ignore[no-untyped-def]
    """A contract on the fixture marina at the monthly summer tariff."""
    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],
        plan=monthly_plan(connection, clock),  # type: ignore[arg-type]
    )


def yard_with_a_boat(connection: sqlite3.Connection, clock) -> tuple:  # type: ignore[no-untyped-def]
    """A yard with one boat booked onto its berth for the first week of July."""
    stack = factories.make_yard(connection, clock)
    record = StayRepository(connection, clock).create(
        owner_id=stack["owner"].id,
        vessel_id=stack["vessel"].id,
        berth_id=stack["berth"].id,
        period=DateRange(date(2026, 7, 1), date(2026, 7, 5)),
        rate_plan_id=stack["plan"].id,
        liveaboard=False,
        actor="ops",
    )
    return connection, clock, {**stack, "stay": record}


def yard_with_a_contract(connection: sqlite3.Connection, clock) -> tuple:  # type: ignore[no-untyped-def]
    """A yard with one summer contract on the monthly tariff, running to November."""
    stack = factories.make_yard(
        connection, clock, plan_code="MED-MONTH", plan_unit=factories.RateUnit.MONTH
    )
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    return connection, clock, {**stack, "contract": contract}


def billed_invoice(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    period: DateRange | None = None,
) -> str:
    """The invoice id of the fixture contract's first billed month."""
    monthly_contract(connection, clock, yard)
    run = bill_contracts(connection, clock, period=period or MAY, actor="ops")
    return run.created[0].invoice_id or ""


def pay(
    connection: sqlite3.Connection,
    clock,
    invoice_id: str,
    amount: str,
    *,
    method: str = "card",
    reference: str | None = None,
    on: date = date(2026, 5, 10),
) -> None:
    """A payment against an invoice, on the day the marina records it."""
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse(amount),
        method=method,
        received_on=on,
        reference=reference,
        actor="ops",
    )


def credit(
    connection: sqlite3.Connection,
    clock,
    invoice_id: str,
    amount: str,
    *,
    reason: str = "Goodwill",
    on: date = date(2026, 6, 2),
) -> None:
    """A credit note against an invoice, on the day the office issued it."""
    CreditNoteRepository(connection, clock).issue(
        invoice_id=invoice_id,
        amount=Money.parse(amount),
        reason=reason,
        issued_on=on,
        actor="ops",
    )
