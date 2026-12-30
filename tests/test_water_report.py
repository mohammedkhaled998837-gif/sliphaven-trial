"""Water read against water billed.

The gap between the two is what the marina gave away through the tariff, so the
report keeps them apart and names it. The figures come from the readings and from
the issued invoices, never from one another.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.water import build_water_report
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.water import WaterReadingRepository
from tests.cli_runner import invoke_json, ok
from tests.cli_yard import live_contract

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


def test_the_report_adds_the_readings_up_per_berth(
    connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict
) -> None:
    berth = str(billed_owner["berth"].id)  # type: ignore[attr-defined]
    row = connection.execute("SELECT id FROM contracts LIMIT 1").fetchone()
    assert row is not None
    readings = WaterReadingRepository(connection, clock)
    readings.record(
        berth_id=berth,
        read_on=date(2026, 5, 2),
        litres=4_000,
        contract_id=str(row["id"]),
        actor="ops",
    )
    report = build_water_report(connection, MAY)
    assert report.metered_litres == 4_000
    assert report.billed_litres == 0
    assert report.included_litres == 4_000
    assert report.revenue.is_zero


def test_a_period_with_no_readings_says_so(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "water", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["metered_litres"] == 0
    assert payload["by_berth"] == []
    body = ok(["report", "water", "--month", "2026-05"], db=cli_yard["db"])
    assert "no water meter was read" in body


def test_the_command_counts_what_was_read_and_what_was_billed(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    ok(
        [
            "water",
            "record",
            "--berth",
            berth,
            "--contract",
            contract,
            "--on",
            "2026-05-05",
            "--litres",
            "3000",
        ],
        db=db,
    )
    payload = invoke_json(["report", "water", "--month", "2026-05"], db=db)[1]
    assert payload["metered_litres"] == 3_000
    assert payload["by_berth"][0]["berth"] == "A1"
    assert payload["billed_litres"] == 0
    assert Money(payload["revenue_cents"]).is_zero
