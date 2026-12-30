"""The monthly run, closing a stay, and the ledger they post to."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.invoicing.stay_close import close_stay
from sliphaven.errors import ConflictError, RuleViolation
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import Account, ChargeKind, InvoiceStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.settings import (
    GRACE_DAYS,
    LATE_DEPARTURE_CENTS_PER_DAY,
    SettingsRepository,
)
from tests.scenarios import billed_invoice, monthly_contract, open_stay

MAY = month_bounds(2026, 5)


def test_a_run_invoices_every_active_contract_and_posts_the_ledger(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = monthly_contract(connection, clock, yard)
    MeterRepository(connection, clock).record(
        berth_id=contract.berth_id,
        read_on=date(2026, 5, 31),
        kwh_milli=150_000,
        contract_id=contract.id,
        actor="ops",
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert len(run.created) == 1
    invoice = InvoiceRepository(connection, clock).get(run.created[0].invoice_id or "")
    assert invoice.status is InvoiceStatus.ISSUED
    assert invoice.number == "INV-2026-0001"
    assert invoice.total == Money.parse("1280.00")  # 1240.00 berth + 40.00 power
    lines = InvoiceRepository(connection, clock).lines_for(invoice.id)
    assert [line.kind for line in lines] == [ChargeKind.BERTH, ChargeKind.POWER, ChargeKind.POWER]
    ledger = LedgerRepository(connection, clock)
    assert ledger.total_debits() == Money.parse("1280.00")
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1280.00")
    assert sum(ledger.trial_balance().values()) == 0


def test_a_second_run_for_the_same_month_bills_nothing_twice(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    monthly_contract(connection, clock, yard)
    first = bill_contracts(connection, clock, period=MAY, actor="ops")
    second = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert len(first.created) == 1
    assert len(second.already_invoiced) == 1
    assert second.new_total == Money.zero()
    assert len(InvoiceRepository(connection, clock).list_all()) == 1


def test_a_dry_run_prices_without_writing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    monthly_contract(connection, clock, yard)
    run = bill_contracts(connection, clock, period=MAY, actor="ops", dry_run=True)
    assert run.total == Money.parse("1240.00")
    assert InvoiceRepository(connection, clock).list_all() == []
    assert LedgerRepository(connection, clock).total_debits() == Money.zero()


def test_a_suspended_contract_is_still_billed_for_the_days_it_was_afloat(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.suspensions import SuspensionRepository

    contract = monthly_contract(connection, clock, yard)
    SuspensionRepository(connection, clock).add(
        contract_id=contract.id,
        period=DateRange(date(2026, 5, 1), date(2026, 5, 11)),
        reason="Boat away cruising",
        actor="ops",
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert run.total == Money.parse("840.00")


def test_an_empty_month_reports_no_work(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    assert bill_contracts(connection, clock, period=MAY, actor="ops").outcomes == ()


def _close(connection: sqlite3.Connection, clock, yard: dict[str, object], stay, on: date):  # type: ignore[no-untyped-def]
    """Close a stay on the fixture marina on the day the boat left."""
    return close_stay(
        connection,
        clock,
        marina_id=yard["marina"].id,  # type: ignore[attr-defined]
        stay_id=stay.id,  # type: ignore[attr-defined]
        checked_out_on=on,
        actor="ops",
    )


def test_closing_a_stay_invoices_it_and_records_the_departure(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = open_stay(connection, clock, yard, checked_in=True)
    settings = SettingsRepository(connection, clock)
    settings.set_int(yard["marina"].id, GRACE_DAYS, 0, actor="ops")  # type: ignore[attr-defined]
    settings.set_int(
        yard["marina"].id,
        LATE_DEPARTURE_CENTS_PER_DAY,
        5000,
        actor="ops",  # type: ignore[attr-defined]
    )
    result = close_stay(
        connection,
        clock,
        marina_id=yard["marina"].id,
        stay_id=stay.id,  # type: ignore[attr-defined]
        checked_out_on=date(2026, 5, 5),
        actor="ops",
    )
    assert result.stay.checked_out_on == date(2026, 5, 5)
    assert result.invoice.total == Money.parse("284.00")  # 225 berth + 9 water + 50 late
    assert [line.kind for line in result.lines] == [
        ChargeKind.BERTH,
        ChargeKind.WATER,
        ChargeKind.LATE_DEPARTURE,
    ]
    assert LedgerRepository(connection, clock).balance(Account.RECEIVABLE) == Money.parse("284.00")


def test_a_stay_must_be_checked_in_before_it_is_closed(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = open_stay(connection, clock, yard)
    with pytest.raises(RuleViolation):
        _close(connection, clock, yard, stay, date(2026, 5, 4))


def test_a_closed_stay_cannot_be_closed_twice(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    stay = open_stay(connection, clock, yard, checked_in=True)
    _close(connection, clock, yard, stay, date(2026, 5, 4))
    with pytest.raises(ConflictError):
        _close(connection, clock, yard, stay, date(2026, 5, 4))


def test_voiding_an_issued_invoice_takes_its_postings_back(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    invoice_id = billed_invoice(connection, clock, yard)
    void_invoice(connection, clock, invoice_id, reason="Billed the wrong berth", actor="ops")
    invoices = InvoiceRepository(connection, clock)
    assert invoices.get(invoice_id).status is InvoiceStatus.VOID
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE).is_zero
    assert ledger.balance(Account.BERTH_REVENUE).is_zero
    assert set(ledger.trial_balance().values()) == {0}
    assert ledger.total_debits() == Money.parse("2480.00")


def test_voiding_the_same_invoice_twice_reverses_it_once(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    invoice_id = billed_invoice(connection, clock, yard)
    for _ in range(2):
        void_invoice(connection, clock, invoice_id, reason="Duplicate run", actor="ops")
    ledger = LedgerRepository(connection, clock)
    assert ledger.total_debits() == Money.parse("2480.00")
    assert ledger.balance(Account.RECEIVABLE).is_zero
