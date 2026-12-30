"""Which berth paid for the season, and which one stood empty.

The dock total hides the shape of a season. A report that shows every berth has to show the
berths that earned nothing too, or the empty ones never get looked at.
"""

from __future__ import annotations

import pytest

from tests.cli_runner import invoke_json, ok


@pytest.fixture()
def marina(cli_yard: dict[str, object]) -> dict[str, object]:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    return cli_yard


def test_every_berth_appears_with_its_own_money(marina: dict[str, object]) -> None:
    payload = invoke_json(
        ["report", "berths", "--from", "2026-05-01", "--to", "2026-06-01"],
        db=marina["db"],
    )[1]
    assert payload["billed_cents"] > 0
    assert len(payload["berths"]) >= 2
    paid = [row for row in payload["berths"] if row["billed_cents"] > 0]
    assert len(paid) == 1
    assert paid[0]["outstanding_cents"] == paid[0]["billed_cents"]
    assert payload["silent_count"] == len(payload["berths"]) - 1


def test_a_berth_that_billed_nothing_is_kept_as_a_row(marina: dict[str, object]) -> None:
    payload = invoke_json(
        ["report", "berths", "--from", "2026-05-01", "--to", "2026-06-01", "--silent-only"],
        db=marina["db"],
    )[1]
    assert payload["berths"]
    assert all(row["billed_cents"] == 0 for row in payload["berths"])


def test_a_payment_moves_the_berth_from_billed_to_settled(marina: dict[str, object]) -> None:
    db = marina["db"]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    ok(
        [
            "payment",
            "record",
            "--invoice",
            str(invoice["number"]),
            "--amount",
            "1240.00",
            "--method",
            "transfer",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(
        ["report", "berths", "--from", "2026-05-01", "--to", "2026-06-01"], db=db
    )[1]
    row = next(found for found in payload["berths"] if found["billed_cents"] > 0)
    assert row["settled_cents"] == row["billed_cents"]
    assert row["outstanding_cents"] == 0


def test_a_dock_filter_leaves_the_other_docks_out(marina: dict[str, object]) -> None:
    everything = invoke_json(
        ["report", "berths", "--from", "2026-05-01", "--to", "2026-06-01"], db=marina["db"]
    )[1]
    chosen = everything["berths"][0]["dock"]
    payload = invoke_json(
        [
            "report",
            "berths",
            "--from",
            "2026-05-01",
            "--to",
            "2026-06-01",
            "--dock",
            chosen,
        ],
        db=marina["db"],
    )[1]
    assert {row["dock"] for row in payload["berths"]} == {chosen}
    elsewhere = invoke_json(
        [
            "report",
            "berths",
            "--from",
            "2026-05-01",
            "--to",
            "2026-06-01",
            "--dock",
            "no-such-dock",
        ],
        db=marina["db"],
    )[1]
    assert elsewhere["berths"] == []
    assert elsewhere["billed_cents"] == 0
