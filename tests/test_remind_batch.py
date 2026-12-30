"""One sitting at the desk, working the whole chase list.

The office opens the list once a week and writes to everybody on it; recording that one invoice at a
time is how the list falls out of step with what actually went out.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def test_a_sitting_writes_to_every_invoice_on_the_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    payload = invoke_json(
        ["remind", "batch", "--channel", "email", "--on", "2026-12-28"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["by_step"] == {"first": 1}
    assert payload["owed_cents"] > 0
    assert payload["written"][0]["reminder"] is not None


def test_a_dry_run_names_who_without_writing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    payload = invoke_json(
        ["remind", "batch", "--channel", "email", "--on", "2026-12-28", "--dry-run"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["written"][0]["reminder"] is None
    listed = invoke_json(["report", "reminders"], db=db)[1]  # type: ignore[arg-type]
    assert len(listed["invoices"]) == 1
    assert listed["invoices"][0]["reminders_sent"] == 0


def test_the_second_sitting_writes_the_second_letter(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    ok(["remind", "batch", "--channel", "email", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["remind", "batch", "--channel", "email", "--on", "2026-12-28"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["by_step"] == {"second": 1}


def test_an_invoice_with_no_letters_left_is_named_not_written_to(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    for day in ("2026-12-01", "2026-12-10", "2026-12-20"):
        ok(["remind", "invoice", number, "--channel", "email", "--on", day], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["remind", "batch", "--channel", "email", "--on", "2027-01-10"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 0
    assert payload["exhausted"] == [number]
