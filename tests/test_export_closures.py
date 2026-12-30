"""The works schedule as a sheet the yard plans the season around."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok


def test_the_sheet_carries_the_berth_and_the_reason(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(
        [
            "closure",
            "add",
            "--berth",
            str(cli_yard["berth"]),
            "--start",
            "2027-01-05",
            "--end",
            "2027-01-10",
            "--reason",
            "replace the pontoon cleat",
        ],
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "closures.csv")
    payload = invoke_json(["export", "closures", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["closures"] == 1
    written = Path(destination).read_text()
    assert "berth,A1" in written
    assert "replace the pontoon cleat" in written
    assert ",5," in written


def test_the_sheet_ahead_carries_who_has_to_move(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    from pathlib import Path

    db = cli_yard["db"]
    ok(
        [
            "closure",
            "add",
            "--berth",
            str(cli_yard["berth"]),
            "--start",
            "2027-01-05",
            "--end",
            "2027-01-09",
            "--reason",
            "replace the pontoon cleat",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "stay",
            "create",
            "--owner",
            str(cli_yard["owner"]),
            "--vessel",
            str(cli_yard["vessel"]),
            "--berth",
            str(cli_yard["berth"]),
            "--plan",
            "MED-NIGHT",
            "--arrival",
            "2027-01-06",
            "--departure",
            "2027-01-08",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = Path(str(tmp_path)) / "closures.csv"
    payload = invoke_json(
        [
            "export",
            "closures-ahead",
            "--from",
            "2027-01-01",
            "--to",
            "2027-02-01",
            "--out",
            str(out),
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["booked"] == 1
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "starts,until,where,days,berths,booked,reason,id"
    assert written[1].startswith("2027-01-05,2027-01-09,berth A1,4,1,1,")
