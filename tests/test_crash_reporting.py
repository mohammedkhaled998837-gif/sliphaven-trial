"""Crashes: a local line always, and a report when a DSN is configured."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from sliphaven.observability.errors import (
    DSN_VARIABLE,
    LOG_VARIABLE,
    capture_exception,
    error_log_path,
    install_error_tracking,
    record_locally,
    report_crash,
)


class FakeSentry(types.ModuleType):
    """A stand-in for the client, recording what the tool asked it to do."""

    def __init__(self) -> None:
        super().__init__("sentry_sdk")
        self.initialised: dict[str, object] = {}
        self.captured: list[BaseException] = []
        self.extras: dict[str, object] = {}

    def init(self, **options: object) -> None:
        self.initialised = options

    def capture_exception(self, error: BaseException) -> None:
        self.captured.append(error)

    def push_scope(self) -> FakeSentry:
        return self

    def __enter__(self) -> FakeSentry:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def set_extra(self, key: str, value: object) -> None:
        self.extras[key] = value


@pytest.fixture()
def fake_sentry(monkeypatch: pytest.MonkeyPatch) -> FakeSentry:
    client = FakeSentry()
    monkeypatch.setitem(sys.modules, "sentry_sdk", client)
    return client


def test_a_crash_is_written_locally_even_with_no_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(DSN_VARIABLE, raising=False)
    target = tmp_path / "state" / "errors.jsonl"
    monkeypatch.setenv(LOG_VARIABLE, str(target))
    error = RuntimeError("the till caught fire")
    sent = report_crash(error, {"command": "report cash"})
    assert sent is False
    entry = json.loads(target.read_text(encoding="utf-8").strip())
    assert entry["error"] == "RuntimeError"
    assert entry["message"] == "the till caught fire"
    assert entry["context"] == {"command": "report cash"}
    assert "RuntimeError: the till caught fire" in entry["traceback"]


def test_each_crash_appends_its_own_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "errors.jsonl"
    monkeypatch.setenv(LOG_VARIABLE, str(target))
    for message in ("first", "second"):
        record_locally(RuntimeError(message), {"command": "report cash"})
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert [json.loads(line)["message"] for line in lines] == ["first", "second"]


def test_the_log_path_follows_the_environment() -> None:
    assert error_log_path({LOG_VARIABLE: "/var/log/sliphaven.jsonl"}) == Path(
        "/var/log/sliphaven.jsonl"
    )
    assert error_log_path({}).as_posix().endswith("state/sliphaven/errors.jsonl")


def test_a_dsn_starts_the_client_without_personal_data(fake_sentry: FakeSentry) -> None:
    assert install_error_tracking({DSN_VARIABLE: "https://key@sentry.invalid/1"}) is True
    assert fake_sentry.initialised["dsn"] == "https://key@sentry.invalid/1"
    assert fake_sentry.initialised["send_default_pii"] is False
    assert fake_sentry.initialised["environment"] == "production"


def test_a_report_carries_the_context_it_was_given(fake_sentry: FakeSentry) -> None:
    error = RuntimeError("boom")
    assert capture_exception(error, {"command": "invoice run"}) is True
    assert fake_sentry.captured == [error]
    assert fake_sentry.extras == {"command": "invoice run"}


def test_a_configured_dsn_sends_and_still_writes_the_local_line(
    fake_sentry: FakeSentry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DSN_VARIABLE, "https://key@sentry.invalid/1")
    monkeypatch.setenv(LOG_VARIABLE, str(tmp_path / "errors.jsonl"))
    assert report_crash(RuntimeError("boom"), {"command": "db migrate"}) is True
    assert len(fake_sentry.captured) == 1
    assert (tmp_path / "errors.jsonl").exists()


def test_a_crash_through_the_command_line_leaves_a_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The surface an operator actually runs, not the reporter on its own."""
    from tests.cli_runner import invoke
    from tests.cli_yard import build_yard

    target = tmp_path / "state" / "errors.jsonl"
    monkeypatch.setenv(LOG_VARIABLE, str(target))
    monkeypatch.delenv(DSN_VARIABLE, raising=False)
    db = build_yard(tmp_path / "marina.db")["db"]

    def explode(*_: object, **__: object) -> None:
        raise RuntimeError("the cash report fell over")

    monkeypatch.setattr("sliphaven.cli.cmd_report_books.build_cash_report", explode)
    with pytest.raises(RuntimeError):
        invoke(["report", "cash", "--month", "2026-06"], db=db)
    entry = json.loads(target.read_text(encoding="utf-8").strip())
    assert entry["error"] == "RuntimeError"
    assert entry["context"]["command"] == "report cash"
    assert entry["context"]["argv"][:2] == ["--db", str(db)]
    assert "RuntimeError: the cash report fell over" in entry["traceback"]
