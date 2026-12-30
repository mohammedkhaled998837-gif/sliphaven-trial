"""What the month gave away, added up across the four ways a bill shrinks.

Each of the four has its own report; nobody adds them up, and a marina giving away a tenth of its
revenue should find that out before the season review.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def test_a_month_that_gave_nothing_away_says_so(cli_yard: dict[str, object]) -> None:
    billed_contract(cli_yard["db"], cli_yard, "2026-06")
    payload = invoke_json(["report", "leakage", "--month", "2026-06"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["total_cents"] == 0
    assert payload["billed_cents"] > 0
    assert payload["share"] == "0.000"
    assert payload["worst"] is None


def test_a_credit_note_is_counted_against_the_month_it_was_raised(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "invoice",
            "credit",
            "--invoice",
            number,
            "--amount",
            "50.00",
            "--reason",
            "shower block closed",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "leakage", "--month", "2026-06"], db=db)[1]  # type: ignore[arg-type]
    assert payload["given_cents"]["credit notes"] == 5000
    assert payload["total_cents"] == 5000
    assert payload["worst"] == "credit notes"
    assert payload["net_cents"] == payload["billed_cents"] - 5000


def test_a_write_off_in_another_month_does_not_reach_this_one(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "invoice",
            "write-off",
            number,
            "--amount",
            "30.00",
            "--reason",
            "owner gone abroad",
            "--on",
            "2026-05-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    may = invoke_json(["report", "leakage", "--month", "2026-05"], db=db)[1]  # type: ignore[arg-type]
    june = invoke_json(["report", "leakage", "--month", "2026-06"], db=db)[1]  # type: ignore[arg-type]
    assert may["given_cents"]["write-offs"] == 3000
    assert june["given_cents"]["write-offs"] == 0


def test_the_history_reads_the_months_one_after_another(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "invoice",
            "credit",
            "--invoice",
            number,
            "--amount",
            "25.00",
            "--reason",
            "power read wrong",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "leakage", "--month", "2026-06", "--months", "3"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["months"] == [{"month": "2026-06", "given_cents": 2500}]
