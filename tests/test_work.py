"""Dockside jobs and the steps a contractor works through.

A job is written down as one sentence and worked through in somebody's head, which is how a job is
called finished with the painting not done.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok


def _job(cli_yard: dict[str, object]) -> str:
    """One job on the yard's berth."""
    return str(
        invoke_json(
            ["work", "add", "weld the bracket", "--berth", str(cli_yard["berth"])],
            db=cli_yard["db"],  # type: ignore[arg-type]
        )[1]["id"]
    )


def test_a_job_carries_its_steps_in_order(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    ok(["work", "step", "add", job, "lift the boat"], db=db)  # type: ignore[arg-type]
    second = invoke_json(["work", "step", "add", job, "weld the bracket"], db=db)[1]  # type: ignore[arg-type]
    assert second["ordinal"] == 2
    listed = invoke_json(["work", "step", "list", job], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 2
    assert listed["done"] == 0
    assert [row["body"] for row in listed["steps"]] == ["lift the boat", "weld the bracket"]


def test_a_step_is_ticked_on_the_day_it_was_done(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    payload = invoke_json(
        ["work", "step", "done", str(step["id"]), "--on", "2026-12-28"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["done"] is True
    assert payload["done_on"] == "2026-12-28"
    listed = invoke_json(["work", "step", "list", job], db=db)[1]  # type: ignore[arg-type]
    assert listed["done"] == 1


def test_a_step_is_not_done_twice(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    ok(["work", "step", "done", str(step["id"])], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["work", "step", "done", str(step["id"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already done" in error


def test_a_step_has_to_say_what_is_done(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    status, _, error = invoke_streams(["work", "step", "add", job, " x "], db=db)  # type: ignore[arg-type]
    assert status == 2
    assert "what is done" in error


def test_a_job_with_a_step_left_is_on_the_report(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    first = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    invoke_json(["work", "step", "add", job, "paint the bracket"], db=db)  # type: ignore[arg-type]
    ok(["work", "step", "done", str(first["id"])], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "open-steps"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["steps"] == 1
    row = payload["jobs"][0]
    assert row["next_step"] == "paint the bracket"
    assert row["remaining"] == 1


def test_a_job_worked_through_leaves_the_report(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    ok(["work", "step", "done", str(step["id"])], db=db)  # type: ignore[arg-type]
    status, out, _ = invoke_streams(["report", "open-steps"], db=db)  # type: ignore[arg-type]
    assert status == 0
    assert "worked through" in out


def test_a_cancelled_job_is_not_chased_for_its_steps(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    invoke_json(["work", "step", "add", job, "lift the boat"], db=db)  # type: ignore[arg-type]
    ok(["work", "cancel", job], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "open-steps"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_a_job_with_steps_open_cannot_be_closed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    invoke_json(["work", "step", "add", job, "paint the bracket"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(["work", "done", job], db=db)  # type: ignore[arg-type]
    assert status == 1
    assert "steps nobody has ticked" in error
    assert invoke_json(["work", "list"], db=db)[1]["orders"][0]["status"] == "open"  # type: ignore[arg-type]


def test_a_job_can_be_closed_anyway_when_the_step_list_was_wrong(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    invoke_json(["work", "step", "add", job, "paint the bracket"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["work", "done", job, "--anyway"], db=db)[1]  # type: ignore[arg-type]
    assert payload["status"] == "done"


def test_a_job_worked_through_closes_without_the_flag(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "paint the bracket"], db=db)[1]  # type: ignore[arg-type]
    ok(["work", "step", "done", str(step["id"])], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["work", "done", job], db=db)[1]  # type: ignore[arg-type]
    assert payload["status"] == "done"


def test_the_open_steps_sheet_goes_to_the_contractor(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    job = _job(cli_yard)
    invoke_json(["work", "step", "add", job, "lift the boat"], db=db)  # type: ignore[arg-type]
    invoke_json(["work", "step", "add", job, "paint the bracket"], db=db)  # type: ignore[arg-type]
    out = Path(str(tmp_path)) / "steps.csv"
    payload = invoke_json(["export", "open-steps", "--out", str(out)], db=db)[1]  # type: ignore[arg-type]
    assert payload["jobs"] == 1
    assert payload["steps"] == 2
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "job,summary,contractor,step,what,days_open"
    assert written[1].split(",")[1] == "weld the bracket"
    assert written[1].split(",")[3] == "1"


def test_a_step_written_against_the_wrong_job_comes_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    payload = invoke_json(["work", "step", "remove", str(step["id"])], db=db)[1]  # type: ignore[arg-type]
    assert payload["removed"] is True
    listed = invoke_json(["work", "step", "list", job], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 0


def test_a_step_already_done_stays_on_the_record(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    job = _job(cli_yard)
    step = invoke_json(["work", "step", "add", job, "lift the boat"], db=db)[1]  # type: ignore[arg-type]
    ok(["work", "step", "done", str(step["id"])], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["work", "step", "remove", str(step["id"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "stays on the record" in error
