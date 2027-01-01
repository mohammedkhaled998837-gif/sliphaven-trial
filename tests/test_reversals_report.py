"""Payments the marina took back: the period's corrections with the reason behind each.

A bounced cheque and a chargeback are the same event to the books, and a run of them is a question
about how the desk takes money, so the report carries the day, the owner, the amount, the method and
how long the money sat there before it came back.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def _reversed(cli_yard: dict[str, object], method: str, on: str, reason: str) -> dict:
    """One billed month, paid, then taken back; returns the reversal payload."""
    db = cli_yard["db"]
    contract = billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][-1]  # type: ignore[arg-type]
    number = str(invoice["number"])
    owed = int(invoice["outstanding_cents"])
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            method,
            "--on",
            "2026-05-04",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payment = invoke_json(["payment", "list", "--invoice", number], db=db)[1]["payments"][-1]  # type: ignore[arg-type]
    return invoke_json(
        ["payment", "reverse", str(payment["id"]), "--reason", reason, "--on", on],
        db=db,  # type: ignore[arg-type]
    )[1] | {"contract": contract}


def test_a_reversal_is_listed_with_its_reason_and_the_days_it_was_held(
    cli_yard: dict[str, object],
) -> None:
    taken = _reversed(cli_yard, "cheque", "2026-05-09", "the cheque bounced")
    payload = invoke_json(["report", "reversals", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["count"] == 1
    row = payload["payments"][0]
    assert row["reason"] == "the cheque bounced"
    assert row["days_held"] == 5
    assert row["amount_cents"] == taken["amount_cents"]
    assert row["reopened"] is True


def test_a_period_with_no_reversal_reads_as_nothing(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "reversals", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["count"] == 0
    assert payload["total_cents"] == 0
    assert payload["payments"] == []


def test_the_money_is_split_by_how_it_was_paid(cli_yard: dict[str, object]) -> None:
    _reversed(cli_yard, "cheque", "2026-05-09", "the cheque bounced")
    payload = invoke_json(["report", "reversals", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert set(payload["by_method"]) == {"cheque"}
    assert payload["by_method"]["cheque"] == payload["total_cents"]


def test_a_reversal_after_the_window_is_not_in_it(cli_yard: dict[str, object]) -> None:
    _reversed(cli_yard, "cheque", "2026-06-02", "the cheque bounced")
    may = invoke_json(["report", "reversals", "--month", "2026-05"], db=cli_yard["db"])[1]
    june = invoke_json(["report", "reversals", "--month", "2026-06"], db=cli_yard["db"])[1]
    assert may["count"] == 0
    assert june["count"] == 1


def test_the_trend_puts_what_came_back_beside_what_was_banked(cli_yard: dict[str, object]) -> None:
    taken = _reversed(cli_yard, "cheque", "2026-05-09", "the cheque bounced")
    payload = invoke_json(["report", "reversal-trend", "--months", "9"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 9
    hit = next(
        month for month in payload["months"] if month["reversed_cents"] == taken["amount_cents"]
    )
    assert hit["count"] == 1
    assert hit["banked_cents"] == taken["amount_cents"]
    assert hit["share"] == "1"


def test_a_month_that_banked_nothing_has_no_share(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "reversal-trend", "--months", "2"], db=cli_yard["db"])[1]
    assert all(month["share"] == "0" for month in payload["months"])
    assert all(month["banked_cents"] == 0 for month in payload["months"])
    assert payload["months"][-1]["month"] == "2026-12"


def test_takings_keep_a_reversed_payment_on_the_day_it_arrived(cli_yard: dict[str, object]) -> None:
    taken = _reversed(cli_yard, "cheque", "2026-06-02", "the cheque bounced")
    payload = invoke_json(["report", "takings", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["total_cents"] == taken["amount_cents"]
    assert payload["reversed_cents"] == 0
    assert payload["net_cents"] == taken["amount_cents"]
    june = invoke_json(["report", "takings", "--month", "2026-06"], db=cli_yard)[1]
    assert june["reversed_cents"] == taken["amount_cents"]
    assert june["net_cents"] == -taken["amount_cents"]


def test_an_owner_who_keeps_bouncing_cheques_is_on_the_list(cli_yard: dict[str, object]) -> None:
    taken = _reversed(cli_yard, "cheque", "2026-05-09", "the cheque bounced")
    payload = invoke_json(["report", "reversal-owners", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert len(payload["owners"]) == 1
    row = payload["owners"][0]
    assert row["count"] == 1
    assert row["taken_back_cents"] == taken["amount_cents"]
    assert row["paid_cents"] == taken["amount_cents"]
    assert row["share"] == "1"
    assert row["owner"]


def test_a_period_with_no_reversal_names_no_owner(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "reversal-owners", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["owners"] == []
