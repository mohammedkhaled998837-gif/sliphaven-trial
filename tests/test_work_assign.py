"""Naming the contractor on an open job, and promising it for a day.

An open job with nobody against it waits for whoever walks past the office. Naming the contractor
puts a name on the sheet, and a promised day is what the office chases instead of watching the job
age in the list.
"""

from __future__ import annotations

import json

from tests.cli_runner import invoke_json, invoke_streams, ok


def _open_job(cli_yard: dict[str, object]) -> str:
    """One open job on the yard's berth, with no contractor against it."""
    db = cli_yard["db"]
    ok(["work", "add", "replace the pontoon cleat", "--berth", str(cli_yard["berth"])], db=db)  # type: ignore[arg-type]
    return str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]


def test_a_job_takes_a_contractor_and_a_promised_day(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    payload = invoke_json(
        ["work", "assign", work, "Dockside Marine", "--due", "2027-01-10"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["contractor"] == "Dockside Marine"
    assert payload["due_on"] == "2027-01-10"


def test_the_name_comes_back_off_a_job_nobody_is_doing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "assign", work, "Dockside Marine"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["work", "assign", work], db=db)[1]  # type: ignore[arg-type]
    assert payload["contractor"] is None


def test_a_job_cannot_be_promised_for_before_it_was_opened(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    code, out, err = invoke_streams(
        ["work", "assign", work, "Dockside Marine", "--due", "2020-01-01"],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "before it was opened" in out + err


def test_a_closed_job_cannot_be_reassigned(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "done", work, "--on", "2026-12-10", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    code, out, err = invoke_streams(["work", "assign", work, "Dockside Marine"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "closed work order cannot be reassigned" in out + err


def test_the_assignment_is_on_the_audit_trail(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "assign", work, "Dockside Marine", "--due", "2027-01-10"], db=db)  # type: ignore[arg-type]
    trail = invoke_json(["audit", "list", "--limit", "50"], db=db)[1]["events"]  # type: ignore[arg-type]
    assigned = [event for event in trail if event["action"] == "work_order.assign"]
    assert assigned
    assert json.loads(assigned[0]["detail"])["contractor"] == "Dockside Marine"


def test_a_job_closed_by_mistake_goes_back_on_the_open_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "done", work, "--on", "2026-12-10", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["work", "reopen", work, "--reason", "still leaking after the repair"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["status"] == "open"
    assert payload["completed_on"] is None
    assert payload["cost_cents"] == 18000


def test_reopening_a_job_that_is_already_open_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    code, out, err = invoke_streams(
        ["work", "reopen", work, "--reason", "nothing to reopen here"],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "already open" in out + err


def test_reopening_needs_a_reason_somebody_can_read(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "done", work, "--on", "2026-12-10", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    code, out, err = invoke_streams(["work", "reopen", work, "--reason", "no"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "needs a reason" in out + err


def test_the_promised_day_moves_without_taking_the_name_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "assign", work, "Dockside Marine", "--due", "2027-01-10"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["work", "promise", work, "--due", "2027-01-17"], db=db)[1]  # type: ignore[arg-type]
    assert payload["due_on"] == "2027-01-17"
    assert payload["contractor"] == "Dockside Marine"


def test_a_promise_before_the_job_was_opened_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    code, out, err = invoke_streams(["work", "promise", work, "--due", "2020-01-01"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "before it was opened" in out + err


def test_a_job_already_promised_for_that_day_says_so(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    work = _open_job(cli_yard)
    ok(["work", "promise", work, "--due", "2027-02-02"], db=db)  # type: ignore[arg-type]
    code, out, err = invoke_streams(["work", "promise", work, "--due", "2027-02-02"], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "already promised for that day" in out + err
