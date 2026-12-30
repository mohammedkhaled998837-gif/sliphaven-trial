"""The cross-table rules hold on a database the repositories built, and are
caught when something outside the tool breaks one."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.domain.integrity import run_checks
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.periods import DateRange
from tests import factories
from tests.cli_runner import invoke_json, ok

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def marina(connection: sqlite3.Connection, clock):
    """One marina with a contract that has been billed."""
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=PERIOD,
    )
    bill_contracts(connection, clock, period=PERIOD, actor="ops")
    return (
        connection,
        clock,
        {**stack, "root": stack["marina"], "contract": contract},
    )


def test_a_database_the_tool_built_breaks_no_rule(marina):
    connection, _, _ = marina
    report = run_checks(connection)
    assert report.is_clean
    assert report.checks_run == 13


def test_an_unbalanced_ledger_group_is_caught(marina):
    connection, _, _ = marina
    connection.execute("UPDATE ledger_entries SET debit_cents = debit_cents + 1 WHERE rowid = 1")
    report = run_checks(connection)
    assert "ledger.balanced" in [finding.check for finding in report.findings]


def test_two_running_contracts_on_one_berth_are_caught(marina):
    connection, clock, yard = marina
    factories.make_yard_contract(
        connection,
        clock,
        yard,
        period=PERIOD,
    )
    report = run_checks(connection)
    assert "contract.no_overlap" in [finding.check for finding in report.findings]


def test_an_invoice_total_that_does_not_match_its_lines_is_caught(marina):
    connection, _, _ = marina
    connection.execute("UPDATE invoices SET total_cents = total_cents + 500")
    report = run_checks(connection)
    assert "invoice.totals" in [finding.check for finding in report.findings]


def test_an_invoice_settled_beyond_its_total_is_caught(marina):
    connection, _, _ = marina
    connection.execute("UPDATE invoices SET paid_cents = total_cents + 1")
    checks = {finding.check for finding in run_checks(connection).findings}
    assert {"invoice.not_overpaid", "payment.matches_invoice"} <= checks


def test_a_contract_whose_vessel_moved_away_is_caught(marina):
    connection, clock, yard = marina
    other = factories.make_owner(connection, clock)
    connection.execute(
        "UPDATE vessels SET owner_id = ? WHERE id = ?", (other.id, yard["vessel"].id)
    )
    report = run_checks(connection)
    assert [finding.check for finding in report.findings] == ["contract.vessel_owner"]


def test_the_cli_reports_a_broken_database_with_a_negative_status(
    connection: sqlite3.Connection, clock, tmp_path: Path
):
    db = tmp_path / "marina.db"
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    connection.execute(
        "INSERT INTO ledger_entries (id, group_id, account, debit_cents, "
        "credit_cents, memo, created_at) VALUES "
        "('led_x', 'grp_x', 'cash', 100, 0, 'hand written', '2026-05-01T00:00:00+00:00')"
    )
    status, payload = invoke_json(["db", "verify"], db=db)
    assert status == 1
    assert payload["clean"] is False
    assert payload["findings"][0]["check"] == "ledger.balanced"
