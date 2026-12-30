"""Importing owners and vessels from a spreadsheet."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.domain.importing.owners import import_owners
from sliphaven.domain.importing.vessels import import_vessels
from sliphaven.errors import StorageError, ValidationError
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository
from tests import factories


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_rows_are_read_with_their_line_numbers(tmp_path: Path) -> None:
    path = write(tmp_path / "owners.csv", "name,email\nA. Fisher,a@example.invalid\n\nB. Owner,\n")
    rows = list(read_rows(path, ("name",)))
    # The reader skips the blank line, so the second row is the third line.
    assert [row.line for row in rows] == [2, 3]
    assert rows[0].values["email"] == "a@example.invalid"


def test_a_missing_column_is_refused_before_any_row(tmp_path: Path) -> None:
    path = write(tmp_path / "owners.csv", "email\nsomeone@example.invalid\n")
    with pytest.raises(ValidationError) as caught:
        list(read_rows(path, ("name",)))
    assert caught.value.details["missing"] == ["name"]


def test_a_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        list(read_rows(tmp_path / "absent.csv", ("name",)))


def test_owners_are_created_and_duplicates_skipped(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    path = write(
        tmp_path / "owners.csv",
        "name,email\nA. Fisher,a@example.invalid\nB. Owner,\nA. Fisher,again@example.invalid\n",
    )
    result = import_owners(connection, clock, path, actor="ops")
    assert result.created_count == 2
    assert result.skipped == 1
    assert result.failures == ()
    assert len(OwnerRepository(connection, clock).list_all()) == 2


def test_a_blank_name_fails_its_row_and_the_rest_continue(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    # The middle row has an empty name but a value in another column, so it is a
    # row with a problem rather than a blank line to skip.
    path = write(tmp_path / "owners.csv", "name,email\nA. Fisher,\n,Broken\nB. Owner,\n")
    result = import_owners(connection, clock, path, actor="ops")
    assert result.created_count == 2
    assert result.failure_count == 1
    assert result.failures[0].line == 3
    assert result.failures[0].code == "input.invalid"
    assert result.is_partial


def test_a_dry_run_writes_nothing(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    path = write(tmp_path / "owners.csv", "name\nA. Fisher\nB. Owner\n")
    result = import_owners(connection, clock, path, actor="ops", dry_run=True)
    assert result.created_count == 2
    assert result.dry_run
    assert OwnerRepository(connection, clock).list_all() == []


def test_vessels_attach_to_their_owner_by_name(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    owner = factories.make_owner(connection, clock, name="A. Fisher")
    path = write(
        tmp_path / "vessels.csv",
        "owner,name,registration,loa,beam,draft,type\n"
        "A. Fisher,Sea Otter,US-1234,11.5,3.6,1.8,sail\n",
    )
    result = import_vessels(connection, clock, path, actor="ops")
    assert result.created_count == 1
    vessel = VesselRepository(connection, clock).find_by_registration("US-1234")
    assert vessel is not None
    assert vessel.owner_id == owner.id
    assert vessel.loa_mm == 11500


def test_a_vessel_with_an_unknown_owner_fails_only_its_row(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    factories.make_owner(connection, clock, name="A. Fisher")
    path = write(
        tmp_path / "vessels.csv",
        "owner,name,registration,loa,beam,draft,type\n"
        "A. Fisher,Sea Otter,US-1,11.5,3.6,1.8,sail\n"
        "Nobody,Ghost,US-2,9,3,1.5,motor\n",
    )
    result = import_vessels(connection, clock, path, actor="ops")
    assert result.created_count == 1
    assert result.failures[0].code == "input.not_found"
    assert "Nobody" in result.failures[0].reason


def test_a_vessel_with_bad_dimensions_fails_only_its_row(
    connection: sqlite3.Connection,
    clock,
    tmp_path: Path,  # type: ignore[no-untyped-def]
) -> None:
    factories.make_owner(connection, clock, name="A. Fisher")
    path = write(
        tmp_path / "vessels.csv",
        "owner,name,registration,loa,beam,draft,type\nA. Fisher,Broken,US-3,eleven,3,1.5,sail\n",
    )
    result = import_vessels(connection, clock, path, actor="ops")
    assert result.created_count == 0
    assert result.failure_count == 1


def test_a_savepoint_name_outside_the_allowlist_is_refused() -> None:
    from sliphaven.domain.importing.runner import SAVEPOINTS, savepoint

    assert savepoint("import_dry_run") in SAVEPOINTS
    with pytest.raises(ValueError):
        savepoint("import_dry_run; DROP TABLE invoices")
