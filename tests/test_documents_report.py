"""The covering papers that have run out or are about to."""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok


def _record(db: object, vessel: object, kind: str, expires: str) -> str:
    """Put one paper on file for a boat."""
    return ok(
        ["vessel", "document", "record", str(vessel), "--kind", kind, "--expires", expires],
        db=db,  # type: ignore[arg-type]
    )


def test_a_lapsed_paper_leads_the_list_and_says_how_long_ago(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "insurance", "2026-11-01")
    payload = invoke_json(["report", "documents", "--days", "60"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["lapsed"] == 1
    assert payload["uncovered"] == 1
    assert payload["documents"][0]["days_left"] < 0
    assert payload["documents"][0]["owner_name"] == "A. Fisher"


def test_a_paper_inside_the_window_is_listed_and_one_outside_is_not(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "survey", "2027-01-20")
    inside = invoke_json(["report", "documents", "--days", "40"], db=db)[1]  # type: ignore[arg-type]
    assert inside["count"] == 1
    assert inside["by_kind"] == {"survey": 1}
    outside = invoke_json(["report", "documents", "--days", "5"], db=db)[1]  # type: ignore[arg-type]
    assert outside["count"] == 0


def test_a_boat_with_no_insurance_at_all_is_named(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    payload = invoke_json(["report", "documents"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert [entry["vessel_name"] for entry in payload["without_cover"]] == ["Sea Otter"]


def test_the_report_answers_for_a_named_day(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "insurance", "2027-02-01")
    payload = invoke_json(["report", "documents", "--on", "2027-01-15", "--days", "30"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["documents"][0]["days_left"] == 17
