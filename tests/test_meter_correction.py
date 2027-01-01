"""A meter reading that was keyed wrong, and the bill that must not disagree with it.

The correction keeps the row, its day and its agreement: the new number replaces the old, what it
said before and why it changed stay beside it, and a month that is already billed is refused because
the invoice has to be corrected first.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reading_correction import correct_reading
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.factories import make_yard_contract


def _reading(cli_yard: dict[str, object], kwh: int = 40) -> tuple[str, str]:
    """A short stay with one reading on it; returns the stay and the reading id."""
    db = cli_yard["db"]
    ok(
        [
            "stay",
            "create",
            "--owner",
            str(cli_yard["owner"]),
            "--vessel",
            str(cli_yard["vessel"]),
            "--berth",
            str(cli_yard["berth"]),
            "--plan",
            "MED-NIGHT",
            "--arrival",
            "2026-06-01",
            "--departure",
            "2026-06-04",
        ],
        db=db,  # type: ignore[arg-type]
    )
    stay = str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])  # type: ignore[arg-type]
    ok(
        [
            "meter",
            "record",
            "--berth",
            str(cli_yard["berth"]),
            "--stay",
            stay,
            "--on",
            "2026-06-03",
            "--kwh",
            str(kwh),
        ],
        db=db,  # type: ignore[arg-type]
    )
    reading = str(
        invoke_json(["meter", "list", "--stay", stay], db=db)[1]["readings"][0]["id"]  # type: ignore[arg-type]
    )
    return stay, reading


def test_a_keyed_wrong_reading_is_corrected_in_place(cli_yard: dict[str, object]) -> None:
    stay, reading = _reading(cli_yard)
    payload = invoke_json(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["was_kwh"] == 40
    assert payload["now_kwh"] == 34
    assert payload["difference_kwh"] == -6
    listed = invoke_json(["meter", "list", "--stay", stay], db=cli_yard["db"])[1]
    assert listed["readings"][0]["kwh_milli"] == 34000


def test_the_reading_keeps_what_it_said_before_and_why(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    ok(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "read the wrong dial"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    listed = invoke_json(["meter", "list", "--stay", _stay], db=cli_yard["db"])[1]
    assert listed["readings"][0]["previous_kwh_milli"] == 40000
    assert listed["readings"][0]["correct_reason"] == "read the wrong dial"
    assert listed["readings"][0]["corrected"] is True


def test_a_correction_needs_a_reason(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    status, _out, errors = invoke_streams(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "no"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "reason" in errors


def test_meter_can_be_corrected_twice(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    ok(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, payload = invoke_json(
        ["meter", "correct", reading, "--kwh", "30", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 0
    assert payload["was_kwh"] == 34
    assert payload["now_kwh"] == 30
    assert payload["difference_kwh"] == -4


def test_a_month_already_billed_is_refused(cli_yard: dict[str, object]) -> None:
    """The bill would say one thing and the meter another, so the invoice is corrected first."""
    db = cli_yard["db"]
    from tests.cli_yard import billed_contract

    contract = billed_contract(db, cli_yard)
    ok(
        [
            "meter",
            "record",
            "--berth",
            str(cli_yard["berth"]),
            "--contract",
            contract,
            "--on",
            "2026-05-10",
            "--kwh",
            "40",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(["invoice", "run", "--month", "2026-05"], db=cli_yard)
    status, _, errors = invoke_streams(
        [
            "meter",
            "record",
            "--berth",
            str(cli_yard["berth"]),
            "--contract",
            contract,
            "--on",
            "2026-05-15",
            "--kwh",
            "45",
        ],
        db=cli_yard,
    )
    assert status == 2
    assert "already billed" in errors
    reading = str(
        invoke_json(["meter", "list", "--contract", contract], db=db)[1]["readings"][0]["id"]  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already billed" in errors


def test_a_correction_cannot_be_dated_in_the_future(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    status, _out, errors = invoke_streams(
        [
            "meter",
            "correct",
            reading,
            "--kwh",
            "34",
            "--reason",
            "a digit was keyed out",
            "--on",
            "2030-01-01",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "after today" in errors


def test_a_reading_below_the_one_before_it_is_refused(
    connection: sqlite3.Connection, clock: FixedClock, plain_yard
) -> None:
    """A meter counts up, so a correction that breaks the ladder is a second typo."""
    _connection, _clock, yard = plain_yard
    contract = make_yard_contract(connection, clock, yard)
    readings = MeterRepository(connection, clock)
    first = readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 5),
        kwh_milli=50_000,
        contract_id=contract.id,
        actor="ops",
    )
    readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 20),
        kwh_milli=80_000,
        contract_id=contract.id,
        actor="ops",
    )
    with pytest.raises(ConflictError):
        readings.correct(
            first.id,
            kwh_milli=90_000,
            reason="a digit was keyed out",
            on=date(2026, 5, 21),
            actor="ops",
        )


def test_the_report_lists_a_correction_with_both_figures(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    ok(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    today = "2026-12"
    payload = invoke_json(
        ["report", "meter-corrections", "--month", today],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    row = payload["readings"][0]
    assert row["was"] == 40_000
    assert row["now"] == 34_000
    assert row["difference"] == -6_000
    assert row["unit"] == "kWh"
    assert payload["moved"] == -6_000
    assert payload["overstated"] == 1
    assert row["reason"] == "a digit was keyed out"


def test_a_period_with_no_correction_reads_as_nothing(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        ["report", "meter-corrections", "--month", "2026-05"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 0
    assert payload["readings"] == []


def test_the_sheet_carries_both_days_and_the_moved_figure(
    cli_yard: dict[str, object], tmp_path
) -> None:
    _stay, reading = _reading(cli_yard)
    ok(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    out = tmp_path / "corrections.csv"
    payload = invoke_json(
        ["export", "meter-corrections", "--month", "2026-12", "--out", str(out)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    assert payload["moved"] == -6_000
    lines = out.read_text().splitlines()
    assert lines[0].startswith("corrected,read_on,berth,agreement")
    assert lines[0].endswith("moved_kwh,moved_bill,reason")
    assert lines[1].split(",")[-1] == "a digit was keyed out"
    assert "2026-06-03" in lines[1]


def _billed_with_power(connection, clock):
    """A monthly contract billed for May with metered power on it, and the reading behind it."""
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.rate_plans import RatePlanRepository
    from tests import factories

    yard = factories.make_monthly_yard(connection, clock)
    RatePlanRepository(connection, clock).add_tier(
        yard["plan"].id, ordinal=1, up_to_kwh_milli=None, cents_per_kwh=22
    )
    contract = factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],
        vessel=yard["vessel"],
        berth=yard["berth"],
        plan=yard["plan"],
    )
    readings = MeterRepository(connection, clock)
    reading = readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 10),
        kwh_milli=40_000,
        contract_id=contract.id,
        actor="ops",
    )
    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    return reading, run.created[0].invoice_id or ""


def test_a_billed_month_moves_the_invoice_when_asked_to_rebill(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    """The bill moves by the same consumption at the rate it already charged."""
    reading, invoice_id = _billed_with_power(connection, clock)
    before = InvoiceRepository(connection, clock).get(invoice_id).outstanding
    correction = correct_reading(
        connection,
        clock,
        reading.id,
        kwh_milli=34_000,
        reason="a digit was keyed out",
        on=clock.today(),
        actor="ops",
        rebill=True,
    )
    after = InvoiceRepository(connection, clock).get(invoice_id).outstanding
    assert correction.rebilled is True
    assert correction.rebilled_cents < 0
    assert after < before
    assert before - after == Money(-correction.rebilled_cents)


def test_a_settled_invoice_frees_the_excess(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    reading, invoice_id = _billed_with_power(connection, clock)
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=invoice.outstanding,
        method="transfer",
        received_on=clock.today(),
        reference=None,
        actor="ops",
    )
    correction = correct_reading(
        connection,
        clock,
        reading.id,
        kwh_milli=34_000,
        reason="a digit was keyed out",
        on=clock.today(),
        actor="ops",
        rebill=True,
    )
    assert correction.rebilled_cents == -132
    assert InvoiceRepository(connection, clock).get(invoice_id).outstanding.cents == -132


def test_the_report_says_what_a_correction_moved_on_a_bill(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    """A correction that reached an invoice is worth a figure, not only a reason."""
    from sliphaven.domain.reports.corrections import build_correction_report
    from sliphaven.periods import month_bounds

    reading, _invoice_id = _billed_with_power(connection, clock)
    correct_reading(
        connection,
        clock,
        reading.id,
        kwh_milli=34_000,
        reason="a digit was keyed out",
        on=clock.today(),
        actor="ops",
        rebill=True,
    )
    today = clock.today()
    found = build_correction_report(connection, month_bounds(today.year, today.month))
    assert found.count == 1
    assert found.rebilled_count == 1
    assert found.rebilled.cents < 0
    assert found.rows[0].reached_a_bill is True


def test_the_history_of_a_reading_shows_who_changed_it(cli_yard: dict[str, object]) -> None:
    _stay, reading = _reading(cli_yard)
    ok(
        ["meter", "correct", reading, "--kwh", "34", "--reason", "a digit was keyed out"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(["meter", "history", reading], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    actions = [event["action"] for event in payload["events"]]
    assert actions == ["meter.record", "meter.correct"]
    assert payload["events"][1]["actor"] == "ops"
    assert "keyed out" in payload["events"][1]["detail"]
    assert payload["kwh_milli"] == 34_000
