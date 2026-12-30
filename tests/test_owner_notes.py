"""What the office was told about an owner, kept where the next person will see it.

A promise to pay on Friday, a complaint, a change of address: the note is the part of the account
that a balance cannot carry.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.cli_runner import invoke_json, invoke_streams, ok


def test_a_note_is_written_against_an_owner(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "promised to settle the May invoice on Friday",
            "--on",
            "2026-05-20",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["noted_on"] == "2026-05-20"
    assert payload["author"] == "ops"
    assert payload["owner"] == str(cli_yard["owner"])


def test_notes_come_back_newest_first(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    for day, text in (
        ("2026-05-02", "asked about the berth price"),
        ("2026-05-09", "paid in cash"),
    ):
        ok(["owner", "note", "add", str(cli_yard["owner"]), text, "--on", day], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 2
    assert payload["notes"][0]["noted_on"] == "2026-05-09"


def test_a_note_that_says_nothing_is_refused(cli_yard: dict[str, object]) -> None:
    status, _out, errors = invoke_streams(
        ["owner", "note", "add", str(cli_yard["owner"]), "hi"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "say something" in errors


def test_an_owner_with_no_notes_reads_as_nothing(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["notes"] == []


def test_a_note_can_be_reached_by_the_owner_name(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        ["owner", "note", "add", "A. Fisher", "asked for a receipt by post"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["owner_name"] == "A. Fisher"


def test_the_briefing_gathers_the_notes_across_accounts(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        ["owner", "note", "add", str(cli_yard["owner"]), "asked about winter rates"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "owner-notes", "--days", "30"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["notes"][0]["owner_name"] == "A. Fisher"
    assert payload["by_owner"] == {"A. Fisher": 1}


def test_a_window_that_has_passed_reads_as_nothing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "asked about winter rates",
            "--on",
            "2026-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "owner-notes", "--days", "7"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def _write_note(db: object, owner: object, body: str) -> str:
    """Write one note and hand back its id."""
    added = invoke_json(["owner", "note", "add", str(owner), body], db=db)[1]  # type: ignore[arg-type]
    return str(added["id"])


def test_a_note_is_rewritten_and_the_old_wording_stays_in_the_audit(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    note_id = _write_note(db, cli_yard["owner"], "will settle Friday")
    payload = invoke_json(["owner", "note", "amend", note_id, "will settle the 12th"], db=db)[1]  # type: ignore[arg-type]
    assert payload["body"] == "will settle the 12th"
    trail = invoke_json(["audit", "list", "--limit", "50"], db=db)[1]["events"]  # type: ignore[arg-type]
    amend = [event for event in trail if event["action"] == "owner.note.amend"]
    assert amend and json.loads(amend[0]["detail"])["was"] == "will settle Friday"


def test_a_note_that_says_nothing_cannot_be_written_over_a_real_one(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    note_id = _write_note(db, cli_yard["owner"], "will settle Friday")
    code, _out, _err = invoke_streams(["owner", "note", "amend", note_id, "  "], db=db)  # type: ignore[arg-type]
    assert code != 0
    listed = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert listed["notes"][0]["body"] == "will settle Friday"


def test_a_note_comes_off_the_account_and_the_trail_remembers_it(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    note_id = _write_note(db, cli_yard["owner"], "wrong owner, meant the slip next door")
    payload = invoke_json(["owner", "note", "remove", note_id], db=db)[1]  # type: ignore[arg-type]
    assert payload["removed"] is True
    listed = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 0
    trail = invoke_json(["audit", "list", "--limit", "50"], db=db)[1]["events"]  # type: ignore[arg-type]
    assert any(event["action"] == "owner.note.remove" for event in trail)


def test_a_note_that_does_not_exist_cannot_be_amended(cli_yard: dict[str, object]) -> None:
    code, out, err = invoke_streams(
        ["owner", "note", "amend", "note-nope", "anything"], db=cli_yard["db"]
    )  # type: ignore[arg-type]
    assert code != 0
    assert "no note with that id" in out + err


def test_a_word_finds_the_note_whichever_account_it_is_on(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["owner", "add", "--name", "B. Okonkwo"], db=db)  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=db)[1]["owners"]  # type: ignore[arg-type]
    other = str(owners[-1]["id"])
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    _write_note(db, other, "will settle the moorage on Friday")
    payload = invoke_json(["owner", "note", "find", "shower"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["notes"][0]["owner_name"] == "A. Fisher"


def test_a_word_that_is_not_there_answers_with_nothing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    payload = invoke_json(["owner", "note", "find", "pontoon"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_a_wildcard_in_the_search_is_a_character_not_a_pattern(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _write_note(db, cli_yard["owner"], "paid 40% of the deposit")
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    payload = invoke_json(["owner", "note", "find", "40%"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert "deposit" in payload["notes"][0]["body"]


def test_the_sheet_writes_every_note_with_its_owner(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    destination = str(tmp_path) + "/notes.csv"  # type: ignore[operator]
    payload = invoke_json(["export", "owner-notes", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["notes"] == 1
    written = Path(destination).read_text()
    assert "A. Fisher" in written
    assert "shower block" in written


def test_a_pinned_note_comes_first_on_the_account(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    older = _write_note(db, cli_yard["owner"], "do not take a cheque from this owner")
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    ok(["owner", "note", "pin", older], db=db)  # type: ignore[arg-type]
    listed = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert listed["notes"][0]["id"] == older
    assert listed["notes"][0]["pinned"] is True


def test_unpinning_puts_the_note_back_in_date_order(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    older = _write_note(db, cli_yard["owner"], "do not take a cheque from this owner")
    newer = _write_note(db, cli_yard["owner"], "asked about the shower block")
    ok(["owner", "note", "pin", older], db=db)  # type: ignore[arg-type]
    ok(["owner", "note", "unpin", older], db=db)  # type: ignore[arg-type]
    listed = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert listed["notes"][0]["id"] == newer


def test_a_note_cannot_be_pinned_twice(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    note = _write_note(db, cli_yard["owner"], "do not take a cheque from this owner")
    ok(["owner", "note", "pin", note], db=db)  # type: ignore[arg-type]
    code, out, err = invoke_streams(["owner", "note", "pin", note], db=db)  # type: ignore[arg-type]
    assert code != 0
    assert "already pinned" in out + err


def test_a_pinned_note_leads_the_handover_sheet(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    note = _write_note(db, cli_yard["owner"], "do not take a cheque from this owner")
    _write_note(db, cli_yard["owner"], "asked about the shower block")
    ok(["owner", "note", "pin", note], db=db)  # type: ignore[arg-type]
    listed = invoke_json(["report", "owner-notes"], db=db)[1]  # type: ignore[arg-type]
    assert listed["notes"][0]["body"].startswith("do not take a cheque")


def test_a_follow_up_comes_back_on_the_day_it_was_set_for(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "ring him back about the fender",
            "--follow-up",
            "2027-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    early = invoke_json(
        ["owner", "note", "due", "--on", "2026-12-29"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert early["count"] == 0
    due = invoke_json(["owner", "note", "due", "--on", "2027-01-05"], db=db)[1]  # type: ignore[arg-type]
    assert due["count"] == 1
    assert due["follow_ups"][0]["owner_name"] == "A. Fisher"
    assert due["follow_ups"][0]["due_on"] == "2027-01-05"


def test_a_follow_up_marked_done_leaves_the_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    written = invoke_json(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "ring him back about the fender",
            "--follow-up",
            "2027-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert written["due_on"] == "2027-01-05"
    ok(["owner", "note", "done", str(written["id"]), "--on", "2027-01-06"], db=db)  # type: ignore[arg-type]
    due = invoke_json(["owner", "note", "due", "--on", "2027-01-07"], db=db)[1]  # type: ignore[arg-type]
    assert due["count"] == 0
    listed = invoke_json(["owner", "note", "list", str(cli_yard["owner"])], db=db)[1]  # type: ignore[arg-type]
    assert listed["notes"][0]["done_on"] == "2027-01-06"


def test_a_follow_up_cannot_come_before_the_note(cli_yard: dict[str, object]) -> None:
    status, _, error = invoke_streams(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "ring him back",
            "--on",
            "2027-01-05",
            "--follow-up",
            "2027-01-01",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "cannot come before" in error


def test_a_follow_up_inside_the_week_shows_before_its_day(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--follow-up",
            "2027-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["owner", "note", "due", "--on", "2027-01-02", "--within", "7"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["within_days"] == 7


def test_a_note_without_a_follow_up_cannot_be_marked_done(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    written = invoke_json(
        ["owner", "note", "add", str(cli_yard["owner"]), "the showers are cold"],
        db=db,  # type: ignore[arg-type]
    )[1]
    status, _, error = invoke_streams(
        ["owner", "note", "done", str(written["id"])],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no follow-up" in error


def test_the_follow_up_report_counts_how_late_each_promise_is(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--on",
            "2027-01-01",
            "--follow-up",
            "2027-01-02",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the shower block",
            "--on",
            "2027-01-01",
            "--follow-up",
            "2027-01-06",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "follow-ups", "--on", "2027-01-08"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["late"] == 2
    assert payload["owners"] == 1
    assert payload["oldest_days"] == 6
    assert payload["follow_ups"][0]["body"] == "the fender again"


def test_a_promise_marked_done_leaves_the_follow_up_report(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    written = invoke_json(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--on",
            "2027-01-01",
            "--follow-up",
            "2027-01-02",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(["owner", "note", "done", str(written["id"]), "--on", "2027-01-02"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "follow-ups", "--on", "2027-01-08"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 0


def test_a_quiet_week_says_nothing_is_waiting(cli_yard: dict[str, object]) -> None:
    status, out, _ = invoke_streams(
        ["report", "follow-ups", "--on", "2026-12-29"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nothing is waiting" in out


def test_the_follow_up_sheet_carries_what_is_late(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--on",
            "2027-01-01",
            "--follow-up",
            "2027-01-02",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = Path(str(tmp_path)) / "follow-ups.csv"
    payload = invoke_json(
        ["export", "follow-ups", "--on", "2027-01-09", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["late"] == 1
    assert payload["oldest_days"] == 7
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "due_on,days_late,owner,promised,id"
    assert written[1].startswith("2027-01-02,7,A. Fisher,the fender again,")


def test_the_counter_sees_the_next_promise_on_the_account(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--follow-up",
            "2027-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the shower block",
            "--follow-up",
            "2027-01-02",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["owner", "show", str(cli_yard["owner"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert len(payload["follow_ups"]) == 2
    assert {row["due_on"] for row in payload["follow_ups"]} == {"2027-01-02", "2027-01-05"}


def test_an_account_with_no_promise_says_none(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["owner", "note", "add", str(cli_yard["owner"]), "the showers are cold"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["owner", "show", str(cli_yard["owner"])],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["follow_ups"] == []


def test_the_follow_ups_can_be_read_for_one_account(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["owner", "add", "--name", "B. Osei", "--email", "b@example.invalid"], db=db)  # type: ignore[arg-type]
    other = str(invoke_json(["owner", "list"], db=db)[1]["owners"][1]["id"])
    ok(
        [
            "owner",
            "note",
            "add",
            str(cli_yard["owner"]),
            "the fender again",
            "--follow-up",
            "2027-01-05",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["owner", "note", "add", other, "the mooring line", "--follow-up", "2027-01-05"],
        db=db,  # type: ignore[arg-type]
    )
    everything = invoke_json(
        ["owner", "note", "due", "--on", "2027-01-06"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert everything["count"] == 2
    mine = invoke_json(
        ["owner", "note", "due", "--on", "2027-01-06", "--owner", other],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert mine["count"] == 1
    assert mine["follow_ups"][0]["owner_name"] == "B. Osei"
