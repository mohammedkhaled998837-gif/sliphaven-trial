"""Owners who look like the same person twice, listed so the office can fold the real ones.

A shared phone or email is strong evidence; a shared name alone is noise, so the pairs come back
strongest first and say why they were paired.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok


def _owner(cli_yard: dict[str, object], name: str, **extra: str) -> str:
    argv = ["owner", "add", "--name", name]
    for flag, value in extra.items():
        argv += [f"--{flag.replace('_', '-')}", value]
    ok(argv, db=cli_yard["db"])  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=cli_yard["db"])[1]["owners"]
    return str(owners[-1]["id"])


def test_two_records_with_one_phone_are_a_pair(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["owner", "contact", str(cli_yard["owner"]), "--phone", "+201000000001"], db=db)  # type: ignore[arg-type]
    _owner(cli_yard, "A. Fischer", phone="+201000000001")
    payload = invoke_json(["report", "duplicates"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["pairs"][0]["reason"] == "the same phone number"


def test_a_shared_name_alone_is_a_weaker_pair(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        ["owner", "contact", str(cli_yard["owner"]), "--email", "one@example.com"],
        db=db,  # type: ignore[arg-type]
    )
    _owner(cli_yard, "A. Fisher", email="two@example.com")
    _owner(cli_yard, "A Fisher")
    payload = invoke_json(["report", "duplicates"], db=db)[1]  # type: ignore[arg-type]
    reasons = [pair["reason"] for pair in payload["pairs"]]
    assert "the same name" in reasons


def test_one_owner_can_be_asked_about_on_its_own(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        ["owner", "contact", str(cli_yard["owner"]), "--email", "one@example.com"],
        db=db,  # type: ignore[arg-type]
    )
    twin = _owner(cli_yard, "A. Fisher", email="one@example.com")
    payload = invoke_json(["report", "duplicates", "--owner", twin], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["pairs"][0]["second"] == twin


def test_a_clean_book_has_no_pairs(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "duplicates"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["pairs"] == []
