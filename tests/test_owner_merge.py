"""Two records for one owner, folded into one.

The same person typed twice means two balances to chase for one owner. Merging moves the boats,
contracts, stays and waiting entries onto the record that survives and leaves the duplicate on file
pointing at it, because invoices and the audit trail already name it.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, invoke_streams, ok


def _second_owner(cli_yard: dict[str, object], *, email: str | None = None) -> str:
    """A second owner record for the same person, with nothing hanging off it yet."""
    argv = ["owner", "add", "--name", "A. Fisher"]
    if email is not None:
        argv += ["--email", email]
    ok(argv, db=cli_yard["db"])  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=cli_yard["db"])[1]["owners"]
    return str(owners[-1]["id"])


def test_a_duplicate_owner_is_folded_into_the_one_that_stays(cli_yard: dict[str, object]) -> None:
    duplicate = _second_owner(cli_yard)
    payload = invoke_json(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["source"] == duplicate
    assert payload["target"] == str(cli_yard["owner"])
    listed = invoke_json(["owner", "list"], db=cli_yard["db"])[1]["owners"]
    assert [owner["id"] for owner in listed] == [str(cli_yard["owner"])]


def test_what_hung_off_the_duplicate_moves_with_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    duplicate = _second_owner(cli_yard)
    ok(
        [
            "vessel",
            "add",
            "--owner",
            duplicate,
            "--name",
            "Second Boat",
            "--registration",
            "US-7",
            "--loa",
            "11.5",
            "--beam",
            "3.6",
            "--draft",
            "1.8",
            "--type",
            "sail",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["moved"]["vessels"] == 1
    vessels = invoke_json(["vessel", "list"], db=db)[1]["vessels"]
    assert all(vessel["owner_id"] == str(cli_yard["owner"]) for vessel in vessels)


def test_a_dry_run_moves_nothing(cli_yard: dict[str, object]) -> None:
    duplicate = _second_owner(cli_yard)
    payload = invoke_json(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"]), "--dry-run"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["dry_run"] is True
    owners = invoke_json(["owner", "list"], db=cli_yard["db"])[1]["owners"]
    assert len(owners) == 2


def test_two_records_with_different_contact_details_are_refused(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    ok(
        ["owner", "contact", str(cli_yard["owner"]), "--email", "one@example.com"],
        db=db,  # type: ignore[arg-type]
    )
    duplicate = _second_owner(cli_yard, email="other@example.com")
    status, _out, errors = invoke_streams(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "different contact" in errors
    same = invoke_json(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"]), "--same-person"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert same["target"] == str(cli_yard["owner"])


def test_a_folded_record_cannot_be_folded_again(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    duplicate = _second_owner(cli_yard)
    ok(["owner", "merge", duplicate, "--into", str(cli_yard["owner"])], db=db)  # type: ignore[arg-type]
    third = _second_owner(cli_yard)
    status, _out, errors = invoke_streams(
        ["owner", "merge", duplicate, "--into", third],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already folded" in errors


def test_an_owner_cannot_be_folded_into_itself(cli_yard: dict[str, object]) -> None:
    status, _out, errors = invoke_streams(
        ["owner", "merge", str(cli_yard["owner"]), "--into", str(cli_yard["owner"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "itself" in errors


def test_a_stay_moves_with_the_owner(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import add_vessel

    db = cli_yard["db"]
    duplicate = _second_owner(cli_yard)
    vessel = add_vessel(db, duplicate, registration="US-88")  # type: ignore[arg-type]
    ok(
        [
            "stay",
            "create",
            "--owner",
            duplicate,
            "--vessel",
            vessel,
            "--berth",
            str(cli_yard["berth"]),
            "--plan",
            "MED-NIGHT",
            "--arrival",
            "2026-06-01",
            "--departure",
            "2026-06-04",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["owner", "merge", duplicate, "--into", str(cli_yard["owner"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["moved"]["stays"] == 1
    assert payload["moved"]["vessels"] == 1


def test_the_duplicate_sheet_lists_the_pairs_to_fold(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    for name in ("Dana Whitlock", "D. Whitlock"):
        ok(
            ["owner", "add", "--name", name, "--email", "dana@fish.example"],
            db=db,  # type: ignore[arg-type]
        )
    destination = str(tmp_path) + "/duplicates.csv"  # type: ignore[operator]
    payload = invoke_json(["export", "duplicates", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["pairs"] >= 1
    assert payload["strong"] >= 1
    written = Path(destination).read_text()
    assert "the same email address" in written
