"""One sitting at the desk, writing to the owners whose plans have slipped.

A plan that is behind gets a letter naming the instalment that slipped; an owner keeping to the
schedule is left alone, because chasing somebody who is paying teaches them to stop answering.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args, sent_on_the_first


def _plan_behind(cli_yard: dict[str, object]) -> str:
    """An invoice with a plan agreed on it and nothing paid against the schedule."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            number,
            "--instalments",
            "3",
            "--every-days",
            "14",
            "--reason",
            "owner asked to stretch it",
            "--on",
            "2026-12-01",
        ],
        db=db,  # type: ignore[arg-type]
    )
    return number


def test_a_plan_that_is_behind_is_written_to_in_one_sitting(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _plan_behind(cli_yard)
    payload = invoke_json(
        ["remind", "plans", "--channel", "email", "--on", "2026-12-28"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["behind_cents"] > 0
    assert payload["written"][0]["reminder"] is not None


def test_a_dry_run_names_the_plan_without_writing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _plan_behind(cli_yard)
    payload = invoke_json(
        ["remind", "plans", "--channel", "email", "--on", "2026-12-28", "--dry-run"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["written"][0]["reminder"] is None


def test_a_plan_that_was_paid_keeps_the_office_quiet(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    number = _plan_behind(cli_yard)
    sent_on_the_first(db)  # type: ignore[arg-type]
    owed = invoke_json(["report", "plans"], db=db)[1]["due_cents"]  # type: ignore[arg-type]
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            "transfer",
            "--on",
            "2026-12-02",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["remind", "plans", "--channel", "email", "--on", "2026-12-28"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 0
