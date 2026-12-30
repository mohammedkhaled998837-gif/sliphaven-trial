"""Late fees month by month.

Charging a fee and waiving it are two different decisions by two different people, and the series is
what shows whether the second is quietly undoing the first.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.domain.reports.late_fees import fee_series
from sliphaven.periods import DateRange, month_bounds

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


def test_a_quiet_month_is_a_row_of_nothing(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    series = fee_series(connection, months=3, ending=month_bounds(2026, 5))
    assert [row.month for row in series] == ["2026-03", "2026-04", "2026-05"]
    assert all(row.charged.is_zero for row in series)
    assert all(row.standing.is_zero for row in series)


def test_a_fee_and_a_waiver_land_in_the_same_month(
    connection: sqlite3.Connection, clock, billed_owner: dict
) -> None:
    from sliphaven.domain.invoicing.late_fee import charge_late_fee, waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 5, 20),
        grace_days=0,
        rate_bps=1800,
        actor="ops",
    )
    waive_late_fee(
        connection,
        clock,
        invoice_id,
        fee.amount,
        reason="the pump was down",
        on=date(2026, 5, 25),
        actor="ops",
    )
    series = fee_series(connection, months=2, ending=month_bounds(2026, 5))
    may = series[-1]
    assert may.charged == fee.amount
    assert may.waived == fee.amount
    assert may.standing.is_zero
    assert may.invoices == 1
    assert series[0].charged.is_zero


def test_the_series_ends_with_the_month_asked_for(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    series = fee_series(connection, months=2, ending=month_bounds(2026, 1))
    assert [row.month for row in series] == ["2025-12", "2026-01"]


def test_the_command_reads_the_trend(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "fee-trend", "--months", "2"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 2
    for row in payload["months"]:
        assert row["kept_cents"] == row["charged_cents"] - row["waived_cents"]
