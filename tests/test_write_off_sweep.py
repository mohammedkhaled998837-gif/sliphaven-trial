"""Giving up on the whole book's old debt in one pass.

Writing an invoice off is a decision. Doing it invoice by invoice at year end is the
same decision made slowly and inconsistently, so the sweep makes it once — and these
tests hold it to the two lines it must not cross: it never writes off a bill the owner
is disputing, and it never writes off money that is still fresh.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.disputes import dispute_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.invoicing.write_off_sweep import write_off_stale
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests.cli_runner import invoke_json, invoke_streams, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def test_a_dry_run_names_the_amount_and_writes_nothing(yard) -> None:
    connection, clock, invoice_id = yard
    on = date(2027, 6, 1)
    sweep = write_off_stale(
        connection,
        clock,
        older_than_days=300,
        reason="never going to arrive",
        on=on,
        actor="ops",
        dry_run=True,
    )
    assert sweep.count == 1
    assert sweep.total == Money.parse("1240.00")
    assert InvoiceRepository(connection, clock).get(invoice_id).outstanding == Money.parse(
        "1240.00"
    )


def test_the_sweep_writes_off_what_is_old_enough(yard) -> None:
    connection, clock, invoice_id = yard
    on = date(2027, 6, 1)
    sweep = write_off_stale(
        connection, clock, older_than_days=300, reason="never going to arrive", on=on, actor="ops"
    )
    assert sweep.total == Money.parse("1240.00")
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.outstanding.is_zero
    assert invoice.written_off == Money.parse("1240.00")


def test_a_disputed_invoice_is_a_question_not_a_debt(yard) -> None:
    connection, clock, invoice_id = yard
    on = date(2027, 6, 1)
    dispute_invoice(
        connection,
        clock,
        invoice_id,
        reason="owner says the berth was double booked",
        on=date(2026, 6, 1),
        actor="ops",
    )
    with pytest.raises(RuleViolation):
        write_off_stale(
            connection,
            clock,
            older_than_days=300,
            reason="never going to arrive",
            on=on,
            actor="ops",
        )
    sweep = write_off_stale(
        connection,
        clock,
        older_than_days=300,
        reason="never going to arrive",
        on=on,
        actor="ops",
        dry_run=True,
    )
    assert sweep.written == ()
    assert sweep.disputed == (InvoiceRepository(connection, clock).get(invoice_id).number,)


def test_money_that_is_still_fresh_is_left_alone(yard) -> None:
    connection, clock, invoice_id = yard
    on = date(2026, 7, 1)
    with pytest.raises(RuleViolation):
        write_off_stale(
            connection,
            clock,
            older_than_days=300,
            reason="never going to arrive",
            on=on,
            actor="ops",
        )
    sweep = write_off_stale(
        connection,
        clock,
        older_than_days=300,
        reason="never going to arrive",
        on=on,
        actor="ops",
        dry_run=True,
    )
    assert sweep.too_recent == (InvoiceRepository(connection, clock).get(invoice_id).number,)


def test_the_reason_and_the_age_are_both_required(yard) -> None:
    connection, clock, _invoice_id = yard
    with pytest.raises(ValidationError, match="reason"):
        write_off_stale(
            connection, clock, older_than_days=300, reason="no", on=date(2027, 6, 1), actor="ops"
        )
    with pytest.raises(ValidationError, match="one day old"):
        write_off_stale(
            connection,
            clock,
            older_than_days=0,
            reason="never going to arrive",
            on=date(2027, 6, 1),
            actor="ops",
        )


def test_a_settled_invoice_is_not_written_off_again(yard) -> None:
    connection, clock, invoice_id = yard
    on = date(2027, 6, 1)
    write_off_stale(
        connection, clock, older_than_days=300, reason="never going to arrive", on=on, actor="ops"
    )
    with pytest.raises(RuleViolation):
        write_off_stale(
            connection,
            clock,
            older_than_days=300,
            reason="never going to arrive",
            on=on,
            actor="ops",
        )
    assert InvoiceRepository(connection, clock).get(invoice_id).written_off == Money.parse(
        "1240.00"
    )


def test_the_command_reports_what_it_did_and_what_it_left(
    cli_yard: dict[str, object], desk_day
) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    desk_day(date(2027, 6, 1))
    payload = invoke_json(
        [
            "invoice",
            "write-off-stale",
            "--older-than",
            "1",
            "--reason",
            "carried a year, never paid",
            "--on",
            "2027-06-01",
            "--dry-run",
        ],
        db=db,
    )[1]
    assert payload["total_cents"] == 124000
    assert payload["dry_run"] is True
    body = ok(
        [
            "invoice",
            "write-off-stale",
            "--older-than",
            "1",
            "--reason",
            "carried a year, never paid",
            "--on",
            "2027-06-01",
        ],
        db=db,
    )
    assert "1 invoice(s)" in body
    status, _, errors = invoke_streams(
        [
            "invoice",
            "write-off-stale",
            "--older-than",
            "1",
            "--reason",
            "carried a year, never paid",
            "--on",
            "2027-06-01",
        ],
        db=db,
    )
    assert status == 1
    assert "rule.rejected" in errors
    assert reference in body


def test_a_write_off_can_be_taken_back(connection, clock, billed_owner) -> None:
    """The invoice owes the money again and the bad debt comes down by the same."""
    from datetime import date

    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.invoicing.write_off_sweep import reverse_write_off
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.invoices import InvoiceRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    invoices.write_off(
        invoice_id,
        Money.parse("200.00"),
        reason="owner gone quiet",
        written_on=date(2026, 5, 20),
        actor="ops",
    )
    restored = reverse_write_off(
        connection,
        clock,
        invoice_id,
        Money.parse("200.00"),
        reason="owner paid after all",
        on=date(2026, 5, 25),
        actor="ops",
    )
    assert restored.written_off.is_zero
    assert restored.outstanding == Money.parse("1240.00")
    rows = connection.execute(
        "SELECT reversed_on, reverse_reason FROM write_offs WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchall()
    assert rows[0]["reversed_on"] == "2026-05-25"
    assert rows[0]["reverse_reason"] == "owner paid after all"


def test_a_reversal_cannot_exceed_what_was_written_off(connection, clock, billed_owner) -> None:
    from datetime import date

    import pytest

    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.invoicing.write_off_sweep import reverse_write_off
    from sliphaven.errors import ConflictError
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(ConflictError):
        reverse_write_off(
            connection,
            clock,
            invoice_id,
            Money.parse("10.00"),
            reason="nothing was written off here",
            on=date(2026, 5, 25),
            actor="ops",
        )


def test_a_reversal_needs_a_reason(connection, clock, billed_owner) -> None:
    from datetime import date

    import pytest

    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.invoicing.write_off_sweep import reverse_write_off
    from sliphaven.errors import ValidationError
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(ValidationError):
        reverse_write_off(
            connection,
            clock,
            invoice_id,
            Money.parse("10.00"),
            reason="no",
            on=date(2026, 5, 25),
            actor="ops",
        )


def test_a_reversed_write_off_stops_being_bad_debt(connection, clock, billed_owner) -> None:
    """The month's report shows what was given up and what is still given up."""
    from datetime import date

    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.invoicing.write_off_sweep import reverse_write_off
    from sliphaven.domain.reports.writeoffs import build_write_off_report
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.invoices import InvoiceRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    invoices.write_off(
        invoice_id,
        Money.parse("300.00"),
        reason="owner gone quiet",
        written_on=date(2026, 5, 20),
        actor="ops",
    )
    reverse_write_off(
        connection,
        clock,
        invoice_id,
        Money.parse("100.00"),
        reason="owner paid part of it",
        on=date(2026, 5, 26),
        actor="ops",
    )
    found = build_write_off_report(connection, month_bounds(2026, 5))
    assert found.total == Money.parse("300.00")
    assert found.standing == Money.parse("200.00")
    assert len(found.reversed) == 1
    assert found.reversed[0].reverse_reason == "owner paid part of it"


def test_the_write_offs_can_be_read_month_by_month(connection, clock, billed_owner) -> None:
    """A month says what was given up; the series says whether it is happening more."""
    from datetime import date

    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.reports.writeoffs import write_off_series
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.invoices import InvoiceRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    InvoiceRepository(connection, clock).write_off(
        invoice_id,
        Money.parse("200.00"),
        reason="owner gone quiet",
        written_on=date(2026, 5, 20),
        actor="ops",
    )
    series = write_off_series(connection, months=3, ending=month_bounds(2026, 5))
    labels = [label for label, *_rest in series]
    assert labels == ["2026-03", "2026-04", "2026-05"]
    assert series[-1][1] == Money.parse("200.00")
    assert series[-1][2] == Money.parse("200.00")
    assert series[0][1].is_zero
