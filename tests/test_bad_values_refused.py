"""A value the office typed wrong is a refusal, never a traceback.

Each command here used to raise a bare Python exception on a bad window, a bad
limit or an id that does not exist: the operator saw a stack trace and a
non-zero status with no explanation, and the waiting list could reach the
database's own foreign-key error. A refusal has to name what was wrong, carry
the tool's own code, and exit with a status a script can branch on.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.cli_runner import invoke_streams, ok

WINDOW = ["--from", "2026-06-01", "--to", "2026-06-01"]


def refused(argv: list[str], db: object) -> str:
    """Run one command that must be refused; return what it told the operator."""
    status, _, errors = invoke_streams(argv, db=db)  # type: ignore[arg-type]
    assert status == 2, f"{argv} exited {status}: {errors[-400:]}"
    assert "Traceback" not in errors, errors[-400:]
    assert errors.strip().endswith("]"), f"{argv} refused without a code: {errors[-400:]}"
    return errors


def test_a_waiting_entry_needs_a_vessel_that_exists(cli_yard: dict[str, object]) -> None:
    errors = refused(
        [
            "waitlist",
            "add",
            "--vessel",
            "NOPE-1",
            "--owner",
            "A. Fisher",
            "--class",
            "medium",
            "--from",
            "2026-06-01",
        ],
        cli_yard,
    )
    assert "no vessel with that id or registration" in errors
    assert "input.not_found" in errors


def test_a_waiting_entry_takes_the_registration_and_the_owner_name(
    cli_yard: dict[str, object],
) -> None:
    output = ok(
        [
            "waitlist",
            "add",
            "--vessel",
            "US-1234",
            "--owner",
            "A. Fisher",
            "--class",
            "medium",
            "--from",
            "2026-06-01",
        ],
        db=cli_yard,
    )
    assert "added to the medium list" in output


def test_a_waiting_entry_cannot_name_somebody_elses_boat(cli_yard: dict[str, object]) -> None:
    ok(["owner", "add", "--name", "B. Tiller", "--email", "b@example.invalid"], db=cli_yard)
    ok(
        [
            "vessel",
            "add",
            "--owner",
            "B. Tiller",
            "--name",
            "Second Wind",
            "--registration",
            "US-9999",
            "--loa",
            "9.5",
            "--beam",
            "3.1",
            "--draft",
            "1.5",
            "--type",
            "sail",
        ],
        db=cli_yard,
    )
    errors = refused(
        [
            "waitlist",
            "add",
            "--vessel",
            "US-9999",
            "--owner",
            "A. Fisher",
            "--class",
            "medium",
            "--from",
            "2026-06-01",
        ],
        cli_yard,
    )
    assert "that vessel belongs to another owner" in errors


@pytest.mark.parametrize(
    "argv",
    [
        ["waitlist", "promote", "--berth", "A1", *WINDOW],
        ["waitlist", "expire", "--days", "0"],
        ["audit", "list", "--limit", "0"],
        ["berth", "free", *WINDOW],
        [
            "closure",
            "impact",
            "--berth",
            "A1",
            "--dock",
            "A",
            "--start",
            "2026-06-01",
            "--end",
            "2026-06-02",
        ],
        ["export", "audit", "--from", "2026-06-02", "--to", "2026-06-01", "--out", "{tmp}/out.csv"],
    ],
    ids=lambda argv: " ".join(argv[:2]) if isinstance(argv, list) else "",
)
def test_a_window_or_a_limit_that_makes_no_sense_is_refused(
    argv: list[str], cli_yard: dict[str, object], tmp_path: Path
) -> None:
    errors = refused([part.format(tmp=tmp_path) for part in argv], cli_yard)
    assert "Error:" in errors or "input.invalid" in errors


def test_the_waiting_list_still_answers_after_a_refusal(cli_yard: dict[str, object]) -> None:
    refused(
        [
            "waitlist",
            "add",
            "--vessel",
            "NOPE-1",
            "--owner",
            "A. Fisher",
            "--class",
            "medium",
            "--from",
            "2026-06-01",
        ],
        cli_yard,
    )
    listing = ok(["waitlist", "list"], db=cli_yard)
    assert "id" in listing
