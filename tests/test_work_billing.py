"""A repair on an owner's berth reaching that owner's bill, once.

A job is closed with what the contractor charged, and until somebody bills it the marina carries the
cost. Billing takes the finished job and puts it on an issued invoice, with the marina's margin on
top when there is one, and writes the figure back on the job so it cannot reach an owner twice.
"""

from __future__ import annotations

import pytest

from sliphaven.domain.work_billing import with_margin
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import billed_contract


def _done_job(cli_yard: dict[str, object], cost: str = "180.00") -> tuple[str, str]:
    """A finished job on the yard's berth and the invoice that month was billed on."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "work",
            "add",
            "replace the pontoon cleat",
            "--berth",
            str(cli_yard["berth"]),
            "--contractor",
            "Dockside Marine",
        ],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "done", work, "--on", "2026-05-20", "--cost", cost], db=db)  # type: ignore[arg-type]
    return work, number


def test_a_finished_job_is_charged_to_the_owner_at_cost(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    payload = invoke_json(
        [
            "work",
            "bill",
            work,
            "--invoice",
            number,
            "--reason",
            "cleat replaced on your berth",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["invoice"] == number
    assert payload["charged_cents"] == 18_000
    assert payload["margin_cents"] == 0


def test_the_margin_is_the_marinas_own(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    payload = invoke_json(
        [
            "work",
            "bill",
            work,
            "--invoice",
            number,
            "--reason",
            "cleat replaced on your berth",
            "--markup",
            "25",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["charged_cents"] == 22_500
    assert payload["margin_cents"] == 4_500


def test_the_charge_lands_on_the_invoice(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    before = invoke_json(["invoice", "show", number], db=cli_yard["db"])[1]["total_cents"]  # type: ignore[arg-type]
    ok(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    after = invoke_json(["invoice", "show", number], db=cli_yard["db"])[1]["total_cents"]  # type: ignore[arg-type]
    assert after == before + 18_000


def test_a_job_cannot_be_billed_twice(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    ok(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already been billed" in errors


def test_an_open_job_has_nothing_to_bill(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "work",
            "add",
            "replace the pontoon cleat",
            "--berth",
            str(cli_yard["berth"]),
        ],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    status, _out, errors = invoke_streams(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "finished job" in errors


def test_a_settled_invoice_has_nowhere_to_put_a_charge(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    owed = invoke_json(["invoice", "show", number], db=cli_yard["db"])[1]["total_cents"]  # type: ignore[arg-type]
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
            "2026-05-21",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "settled" in errors


def test_a_margin_is_the_cost_with_the_percentage_on_top() -> None:
    assert with_margin(Money.parse("100.00"), 25) == Money.parse("125.00")
    assert with_margin(Money.parse("10.00"), 0) == Money.parse("10.00")


def test_a_negative_margin_is_refused() -> None:
    with pytest.raises(ValidationError):
        with_margin(Money.parse("100.00"), -5)


def test_the_report_names_the_jobs_nobody_billed(cli_yard: dict[str, object]) -> None:
    """The money leaves the marina when the contractor is paid, so an unbilled job is a loss."""
    work, _number = _done_job(cli_yard)
    payload = invoke_json(["report", "unbilled-work"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["total_cents"] == 18_000
    assert payload["jobs"][0]["work_order"] == work
    assert payload["by_contractor_cents"] == {"Dockside Marine": 18_000}


def test_a_billed_job_leaves_the_report(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    ok(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "unbilled-work"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["total_cents"] == 0


def test_the_sheet_is_written_for_the_office(cli_yard: dict[str, object], tmp_path) -> None:
    work, _number = _done_job(cli_yard)
    out = tmp_path / "unbilled.csv"
    payload = invoke_json(
        ["export", "unbilled-work", "--out", str(out)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    assert payload["total_cents"] == 18_000
    lines = out.read_text().splitlines()
    assert lines[0] == "work_order,completed,where,summary,contractor,cost"
    assert work in lines[1]
    assert "Dockside Marine" in lines[1]


def test_the_list_says_what_a_job_was_billed_at(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    before = invoke_json(["work", "list"], db=cli_yard["db"])[1]["orders"][0]  # type: ignore[arg-type]
    assert before["billed_cents"] == 0
    ok(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    after = invoke_json(["work", "list"], db=cli_yard["db"])[1]["orders"][0]  # type: ignore[arg-type]
    assert after["billed_cents"] == 18_000
    assert after["invoice_id"]


def test_the_margin_report_says_what_the_marina_kept(cli_yard: dict[str, object]) -> None:
    work, number = _done_job(cli_yard)
    ok(
        [
            "work",
            "bill",
            work,
            "--invoice",
            number,
            "--reason",
            "cleat replaced on your berth",
            "--markup",
            "25",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "work-margin", "--month", "2026-12"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["charged_cents"] == 22_500
    assert payload["cost_cents"] == 18_000
    assert payload["margin_cents"] == 4_500
    assert payload["by_contractor"]["Dockside Marine"] == {
        "cost_cents": 18_000,
        "charged_cents": 22_500,
    }


def test_the_variance_report_says_which_way_a_job_went(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "work",
            "add",
            "replace the pontoon cleat",
            "--berth",
            str(cli_yard["berth"]),
            "--contractor",
            "Dockside Marine",
            "--estimate",
            "150.00",
        ],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "done", work, "--on", "2026-12-02", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "work-variance", "--month", "2026-12"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["quoted_cents"] == 15_000
    assert payload["actual_cents"] == 18_000
    assert payload["variance_cents"] == 3_000
    assert payload["over_count"] == 1
    assert payload["by_contractor_cents"] == {"Dockside Marine": 3_000}


def test_a_job_with_no_quote_is_not_in_the_variance(cli_yard: dict[str, object]) -> None:
    _work, _number = _done_job(cli_yard)
    payload = invoke_json(["report", "work-variance", "--month", "2026-05"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["quoted_cents"] == 0


def test_a_job_on_one_berth_cannot_be_charged_to_another(cli_yard: dict[str, object]) -> None:
    """Billing the wrong owner is the one mistake a marina hears about from a lawyer."""
    from tests.cli_yard import add_vessel

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    other = add_vessel(db, str(cli_yard["owner"]), registration="US-9999")
    dock = str(invoke_json(["dock", "list"], db=db)[1]["docks"][0]["code"])
    ok(
        [
            "berth",
            "add",
            "--dock",
            dock,
            "--code",
            "B2",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
        ],
        db=db,  # type: ignore[arg-type]
    )
    second = str(invoke_json(["berth", "list"], db=db)[1]["berths"][-1]["id"])  # type: ignore[arg-type]
    ok(
        [
            "work",
            "add",
            "replace the cleat on B2",
            "--berth",
            second,
            "--contractor",
            "Dockside Marine",
        ],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "done", work, "--on", "2026-05-20", "--cost", "90.00"], db=db)  # type: ignore[arg-type]
    status, _out, errors = invoke_streams(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "another berth" in errors
    assert other


def test_the_variance_sheet_carries_the_quote_and_the_cost(
    cli_yard: dict[str, object], tmp_path
) -> None:
    db = cli_yard["db"]
    ok(
        [
            "work",
            "add",
            "replace the pontoon cleat",
            "--berth",
            str(cli_yard["berth"]),
            "--estimate",
            "150.00",
        ],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "done", work, "--on", "2026-12-02", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    out = tmp_path / "variance.csv"
    payload = invoke_json(
        ["export", "work-variance", "--month", "2026-12", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    assert payload["variance_cents"] == 3_000
    lines = out.read_text().splitlines()
    assert lines[0].endswith("quoted,cost,over")
    assert "150.00" in lines[1] and "180.00" in lines[1]


def test_a_billed_job_cannot_be_called_off(cli_yard: dict[str, object]) -> None:
    """The owner has been charged, so the work happened: calling it off leaves a charge behind."""
    work, number = _done_job(cli_yard)
    ok(
        ["work", "bill", work, "--invoice", number, "--reason", "cleat replaced on your berth"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    status, _out, errors = invoke_streams(
        ["work", "cancel", work],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "cannot be called off" in errors


def test_a_job_that_was_never_billed_can_still_be_called_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        ["work", "add", "replace the pontoon cleat", "--berth", str(cli_yard["berth"])],
        db=db,  # type: ignore[arg-type]
    )
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "cancel", work], db=db)  # type: ignore[arg-type]
    listed = invoke_json(["work", "list"], db=db)[1]["orders"][0]  # type: ignore[arg-type]
    assert listed["status"] == "cancelled"
