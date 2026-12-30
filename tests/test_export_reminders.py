"""The chase log as a sheet: the proof of what the office sent and when."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def test_the_sheet_carries_each_letter_with_its_step(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(["remind", "invoice", number, "--channel", "email", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "remind",
            "invoice",
            number,
            "--channel",
            "post",
            "--on",
            "2026-12-15",
            "--note",
            "posted a second letter",
        ],
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "reminders.csv")
    payload = invoke_json(["export", "reminders", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["reminders"] == 2
    assert payload["by_channel"] == {"email": 1, "post": 1}
    written = Path(destination).read_text()
    assert number in written
    assert "second" in written


def test_the_window_leaves_out_the_older_letters(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(["remind", "invoice", number, "--channel", "email", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "reminders.csv")
    payload = invoke_json(
        ["export", "reminders", "--since", "2026-12-15", "--out", destination],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["reminders"] == 0
