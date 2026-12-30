"""How big the marina's file is, and giving the empty pages back."""

from __future__ import annotations

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def test_the_size_of_the_file_is_reported_in_pages(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["db", "size"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["bytes"] > 0
    assert payload["page_size"] > 0
    assert payload["page_count"] > 0
    assert 0.0 <= payload["free_share"] <= 1.0


def test_the_tables_are_counted_largest_first(cli_yard: dict[str, object]) -> None:
    billed_contract(cli_yard["db"], cli_yard, "2026-05")
    payload = invoke_json(["db", "tables"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    counted = {entry["table"]: entry["rows"] for entry in payload["tables"]}
    assert counted["invoices"] == 1
    assert counted["contracts"] == 1
    rows = [entry["rows"] for entry in payload["tables"]]
    assert rows == sorted(rows, reverse=True)


def test_compacting_gives_the_free_pages_back(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["owner", "add", "--name", "Z. Mbeki"], db=db)  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=db)[1]["owners"]  # type: ignore[arg-type]
    payload = invoke_json(["db", "compact", "--force"], db=db)[1]  # type: ignore[arg-type]
    assert payload["after_bytes"] <= payload["before_bytes"]
    assert payload["reclaimed_bytes"] >= 0
    assert payload["free_pages_after"] == 0
    still_there = invoke_json(["owner", "list"], db=db)[1]["owners"]  # type: ignore[arg-type]
    assert len(still_there) == len(owners)


def test_a_file_with_nothing_free_is_left_alone(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["db", "compact"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["free_pages_before"] == payload["free_pages_after"]


def test_the_database_is_still_whole_after_compacting(cli_yard: dict[str, object]) -> None:
    ok(["db", "compact", "--force"], db=cli_yard["db"])  # type: ignore[arg-type]
    checked = invoke_json(["db", "check"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert checked["integrity"] == "ok"
