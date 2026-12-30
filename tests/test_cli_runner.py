"""The runner takes a fixture or a path, and refuses anything else.

A fixture handed to the runner without being requested resolves to the fixture
function. Opening that as a database writes a file named after the function into
the working directory, which is how a stray database ended up committed once.
The refusal is what makes that mistake a failure instead of a file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.cli_runner import database_path


def test_a_path_is_used_as_it_is(tmp_path: Path) -> None:
    target = tmp_path / "marina.db"
    assert database_path(target) == target


def test_a_yard_fixture_gives_up_its_database(tmp_path: Path) -> None:
    target = tmp_path / "marina.db"
    assert database_path({"db": target}) == target


def test_a_fixture_function_is_refused() -> None:
    def yard() -> None:  # pragma: no cover - never called
        pass

    with pytest.raises(TypeError, match="pass the yard fixture or a Path"):
        database_path(yard)  # type: ignore[arg-type]
