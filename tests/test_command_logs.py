"""One structured line per command, on standard error, never on standard output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.cli_runner import invoke_streams
from tests.cli_yard import build_yard


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    return build_yard(tmp_path / "marina.db")["db"]  # type: ignore[return-value]


def lines(stderr: str) -> list[dict]:
    """The structured lines, which share the stream with the error message."""
    return [json.loads(line) for line in stderr.splitlines() if line.startswith("{")]


def test_a_finished_command_writes_one_line_on_standard_error(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLIPHAVEN_LOG_LEVEL", "INFO")
    status, out, err = invoke_streams(["report", "summary", "--json"], db=db)
    assert status == 0
    assert json.loads(out)["berths"] >= 1
    entry = lines(err)[-1]
    assert entry["event"] == "command.done"
    assert entry["command"] == "report summary"
    assert entry["level"] == "info"
    assert entry["elapsed_ms"] >= 0


def test_a_refused_command_is_logged_as_a_warning(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLIPHAVEN_LOG_LEVEL", "INFO")
    status, _, err = invoke_streams(["contract", "show", "ctr-missing"], db=db)
    assert status == 2
    entry = lines(err)[-1]
    assert entry["event"] == "command.refused"
    assert entry["code"] == "input.not_found"
    assert entry["command"] == "contract show"


def test_the_default_level_keeps_the_stream_quiet(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SLIPHAVEN_LOG_LEVEL", raising=False)
    status, out, err = invoke_streams(["report", "summary", "--json"], db=db)
    assert status == 0
    assert err.strip() == ""
    assert json.loads(out)["berths"] >= 1
