"""Contact details: what the marina will send to, and what it refuses to store.

An address that cannot receive mail is worse than none: it looks recorded, the
office stops asking, and the reminder goes nowhere. These tests pin the shape the
tool accepts and the refusals it gives for the rest.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sliphaven.domain.contacts import check_email, check_phone
from sliphaven.errors import ValidationError
from tests.cli_runner import invoke_json, invoke_streams, ok


@pytest.mark.parametrize(
    "address",
    ["a@example.invalid", "first.last+tag@marina.example.co", "owner_1@sub.domain.example"],
)
def test_an_address_that_can_receive_mail_is_accepted(address: str) -> None:
    assert check_email(address) == address


@pytest.mark.parametrize(
    "address", ["not-an-email", "a@b", "a b@example.invalid", "@example.invalid"]
)
def test_an_address_that_cannot_is_refused(address: str) -> None:
    with pytest.raises(ValidationError, match="not an email address"):
        check_email(address)


def test_an_empty_detail_clears_the_field() -> None:
    assert check_email("   ") is None
    assert check_email(None) is None
    assert check_phone(None) is None


@pytest.mark.parametrize("number", ["+201061998837", "+20 106 199 8837", "(02) 2345-6789"])
def test_a_phone_number_the_office_would_write_is_accepted(number: str) -> None:
    assert check_phone(number) == number


@pytest.mark.parametrize("number", ["12", "phone", "+20 106", "abcdefgh"])
def test_a_phone_number_that_is_not_one_is_refused(number: str) -> None:
    with pytest.raises(ValidationError, match="not a phone number"):
        check_phone(number)


def test_the_command_refuses_a_bad_address_and_keeps_the_old_one(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    owner = str(cli_yard["owner"])
    status, _, errors = invoke_streams(["owner", "contact", owner, "--email", "nope"], db=db)
    assert status == 2
    assert "input.invalid" in errors
    assert invoke_json(["owner", "show", owner], db=db)[1]["name"] == "A. Fisher"
    ok(["owner", "contact", owner, "--email", "a.fisher@example.invalid"], db=db)
    listed = invoke_json(["owner", "list"], db=db)[1]["owners"][0]
    assert listed["email"] == "a.fisher@example.invalid"


def test_the_owner_screen_carries_the_way_to_reach_them(cli_yard: dict[str, object]) -> None:
    """The counter is asked for a phone number while the owner is on the line."""
    db = cli_yard["db"]
    owner = str(cli_yard["owner"])
    ok(
        [
            "owner",
            "contact",
            owner,
            "--email",
            "a.fisher@example.invalid",
            "--phone",
            "+201061998837",
        ],
        db=db,
    )
    payload = invoke_json(["owner", "show", owner], db=db)[1]
    assert payload["email"] == "a.fisher@example.invalid"
    assert payload["phone"] == "+201061998837"
    body = ok(["owner", "show", owner], db=db)
    assert "+201061998837" in body


def test_an_imported_owner_with_a_bad_address_is_reported_not_created(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    """The importer is a second way in, so it goes through the same check."""
    from tests.cli_runner import invoke_streams

    db = cli_yard["db"]
    sheet = tmp_path / "owners.csv"
    sheet.write_text(
        "name,email,phone\nB. Tiller,not-an-email,\nC. Reeve,c@example.invalid,+201000000000\n"
    )
    status, _, errors = invoke_streams(["import", "owners", "--file", str(sheet)], db=db)
    # A partial import is a refusal with a code: one row was created, one was not.
    assert status == 1
    assert "result.partial" in errors
    assert "1 row(s) failed" in errors
    listed = {owner["name"]: owner for owner in invoke_json(["owner", "list"], db=db)[1]["owners"]}
    assert "B. Tiller" not in listed
    assert listed["C. Reeve"]["email"] == "c@example.invalid"
