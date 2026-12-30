"""Charges the tariff does not cover.

A broken cleat or a lost key is real money the marina spent and should bill, and the
invoice is where it belongs. These tests hold the two things that make it safe: the
invoice and the ledger agree afterwards, and a bill the office is already arguing about
does not grow while the argument is open.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.disputes import dispute_invoice
from sliphaven.domain.invoicing.charges import add_charge
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.enums import Account, ChargeKind
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from tests.cli_runner import invoke_json, invoke_streams, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def _add(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, amount: str = "85.00"):
    return add_charge(
        connection,
        clock,
        invoice_id,
        kind=ChargeKind.ADJUSTMENT,
        description="broken cleat replaced",
        amount=Money.parse(amount),
        on=date(2026, 5, 20),
        actor="ops",
    )


def test_a_charge_raises_the_invoice_and_the_ledger_together(yard) -> None:
    connection, clock, invoice_id = yard
    added = _add(connection, clock, invoice_id)
    assert added.invoice.total == Money.parse("1325.00")
    assert added.invoice.outstanding == Money.parse("1325.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.OTHER_REVENUE) == Money.parse("-85.00")
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1325.00")


def test_the_line_carries_the_description(yard) -> None:
    connection, clock, invoice_id = yard
    _add(connection, clock, invoice_id)
    lines = InvoiceRepository(connection, clock).lines_for(invoice_id)
    assert [line.description for line in lines][-1] == "broken cleat replaced"
    assert lines[-1].kind is ChargeKind.ADJUSTMENT


def test_a_disputed_invoice_does_not_grow(yard) -> None:
    """The argument is about the bill; adding to it mid-argument is not a reply."""
    connection, clock, invoice_id = yard
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner says the berth was double booked",
        on=date(2026, 5, 10),
        actor="ops",
    )
    with pytest.raises(ConflictError, match="disputed"):
        _add(connection, clock, invoice_id)


def test_a_late_fee_is_not_a_manual_charge(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ValidationError, match="own command"):
        add_charge(
            connection,
            clock,
            invoice_id,
            kind=ChargeKind.LATE_FEE,
            description="late again",
            amount=Money.parse("5.00"),
            on=date(2026, 5, 20),
            actor="ops",
        )


def test_the_description_and_the_amount_are_checked(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ValidationError, match="description"):
        add_charge(
            connection,
            clock,
            invoice_id,
            kind=ChargeKind.ADJUSTMENT,
            description="no",
            amount=Money.parse("5.00"),
            on=date(2026, 5, 20),
            actor="ops",
        )
    with pytest.raises(ValidationError, match="positive"):
        add_charge(
            connection,
            clock,
            invoice_id,
            kind=ChargeKind.ADJUSTMENT,
            description="nothing much",
            amount=Money(0),
            on=date(2026, 5, 20),
            actor="ops",
        )


def test_a_draft_invoice_takes_the_charge_on_its_lines(yard) -> None:
    """A bill not yet issued is corrected, so its own edit path is the one that runs."""
    connection, clock, invoice_id = yard
    invoices = InvoiceRepository(connection, clock)
    draft = invoices.create(
        subject_kind="contract",
        subject_id=invoices.get(invoice_id).subject_id,
        period=month_bounds(2026, 6),
        lines=[
            ChargeLine(
                kind=ChargeKind.BERTH,
                description="Berth, June",
                quantity_milli=1000,
                unit_amount=Money.parse("10.00"),
            )
        ],
        issue=False,
        actor="ops",
    )
    with pytest.raises(ConflictError, match="issued invoice"):
        add_charge(
            connection,
            clock,
            draft.id,
            kind=ChargeKind.ADJUSTMENT,
            description="broken cleat replaced",
            amount=Money.parse("5.00"),
            on=date(2026, 5, 20),
            actor="ops",
        )


def test_the_command_reports_the_new_balance(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    payload = invoke_json(
        [
            "invoice",
            "charge",
            "--invoice",
            reference,
            "--kind",
            "adjustment",
            "--description",
            "broken cleat replaced",
            "--amount",
            "85.00",
        ],
        db=db,
    )[1]
    assert payload["amount_cents"] == 8500
    assert payload["total_cents"] == 132500
    body = ok(
        [
            "invoice",
            "charge",
            "--invoice",
            reference,
            "--kind",
            "adjustment",
            "--description",
            "broken cleat replaced",
            "--amount",
            "85.00",
        ],
        db=db,
    )
    assert "added to" in body
    status, _, errors = invoke_streams(
        [
            "invoice",
            "charge",
            "--invoice",
            reference,
            "--kind",
            "late_fee",
            "--description",
            "late again",
            "--amount",
            "5.00",
        ],
        db=db,
    )
    assert status == 2
    assert "late_fee" in errors


def test_a_charge_can_be_taken_back_off_with_a_credit_note(yard) -> None:
    """The correction leaves a document behind: the bill the owner saw said the charge."""
    connection, clock, invoice_id = yard
    _add(connection, clock, invoice_id, "120.00")
    from sliphaven.domain.invoicing.charges import reverse_charge
    from sliphaven.store.repositories.invoices import InvoiceRepository

    updated = reverse_charge(
        connection,
        clock,
        invoice_id,
        Money.parse("120.00"),
        reason="wrong berth on the repair",
        on=date(2026, 5, 21),
        actor="desk",
    )
    assert updated.credited == Money.parse("120.00")
    assert updated.outstanding == InvoiceRepository(connection, clock).get(invoice_id).outstanding
    notes = connection.execute(
        "SELECT reason FROM credit_notes WHERE invoice_id = ?", (invoice_id,)
    ).fetchall()
    assert notes[0]["reason"] == "charge reversed: wrong berth on the repair"


def test_a_reversal_cannot_exceed_the_invoice_total(yard) -> None:
    import pytest

    from sliphaven.domain.invoicing.charges import reverse_charge
    from sliphaven.errors import ConflictError

    connection, clock, invoice_id = yard
    with pytest.raises(ConflictError):
        reverse_charge(
            connection,
            clock,
            invoice_id,
            Money.parse("9999.00"),
            reason="more than the bill",
            on=date(2026, 5, 21),
            actor="desk",
        )
