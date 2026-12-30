"""Reading back what the office put on bills by hand.

The report is the answer to "who added money to a bill, and why", so it has to name the
invoice and the owner, keep the words the office used, add the kinds up, and count what each
person put on. A tariff line never appears here: only a charge somebody typed does.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.charges import add_charge
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.manual_charges import build_charge_log
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.enums import ChargeKind
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice = run.created[0]
    return connection, clock, invoice.invoice_id or ""


def _add(connection, clock, invoice_id: str, amount: str, description: str, kind=ChargeKind.BERTH):
    return add_charge(
        connection,
        clock,
        invoice_id,
        kind=kind,
        description=description,
        amount=Money.parse(amount),
        on=date(2026, 5, 20),
        actor="desk",
    )


def test_a_charge_is_named_with_its_invoice_and_owner(billed) -> None:
    connection, clock, invoice_id = billed
    _add(connection, clock, invoice_id, "120.00", "broken cleat at C4")
    found = build_charge_log(connection, MAY)
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.invoice_number.startswith("INV-2026-")
    assert row.owner_name == "A. Fisher"
    assert row.description == "broken cleat at C4"
    assert row.amount == Money.parse("120.00")
    assert row.actor == "desk"


def test_the_kinds_are_added_up_largest_first(billed) -> None:
    connection, clock, invoice_id = billed
    _add(connection, clock, invoice_id, "120.00", "broken cleat at C4")
    _add(connection, clock, invoice_id, "40.00", "water can left on", kind=ChargeKind.WATER)
    _add(connection, clock, invoice_id, "60.00", "second night alongside", kind=ChargeKind.BERTH)
    found = build_charge_log(connection, MAY)
    grouped = found.by_kind()
    assert list(grouped) == ["berth", "water"]
    assert grouped["berth"] == Money.parse("180.00")
    assert found.total == Money.parse("220.00")
    assert found.invoices == 1


def test_the_people_who_charged_are_counted(billed) -> None:
    connection, clock, invoice_id = billed
    _add(connection, clock, invoice_id, "10.00", "key cut for the gate")
    found = build_charge_log(connection, MAY)
    assert found.by_actor() == {"desk": 1}


def test_a_tariff_line_is_not_a_manual_charge(billed) -> None:
    connection, _clock, _invoice_id = billed
    found = build_charge_log(connection, month_bounds(2026, 5))
    assert found.rows == ()
    assert found.total.is_zero


def test_the_command_prints_the_charge_and_the_total(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    ok(
        [
            "invoice",
            "charge",
            "--invoice",
            number,
            "--kind",
            "berth",
            "--description",
            "broken cleat at C4",
            "--amount",
            "120.00",
        ],
        db=db,
    )
    month = invoke_json(["report", "manual-charges", "--month", "2026-12"], db=db)[1]
    assert month["count"] == 1
    assert month["total_cents"] == 12000
    assert month["by_kind_cents"] == {"berth": 12000}
    body = ok(["report", "manual-charges", "--month", "2026-12"], db=db)
    assert "broken cleat at C4" in body
    assert "in total" in body
