"""Health, metrics and crash reporting: the surfaces an operator runs unattended."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.observability.errors import DSN_VARIABLE, install_error_tracking, start_client
from sliphaven.observability.health import MIN_FREE_BYTES, Check, HealthReport, check_health
from sliphaven.observability.metrics import collect_metrics, render_prometheus
from sliphaven.store.migrations import load_migrations
from tests.cli_runner import invoke, ok


def healthy(connection: sqlite3.Connection, clock: FixedClock, path: Path):
    return check_health(connection, path, clock=clock)


def test_a_migrated_database_is_healthy(
    connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path
):
    report = healthy(connection, clock, tmp_path / "marina.db")
    assert report.is_healthy
    assert [check.name for check in report.checks] == [
        "database.reachable",
        "schema.current",
        "database.foreign_keys",
        "database.writable",
        "disk.free",
        "clock.readable",
    ]


def test_a_pending_migration_makes_the_tool_unhealthy(
    connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path
):
    connection.execute("DELETE FROM schema_migrations WHERE version = 4")
    report = healthy(connection, clock, tmp_path / "marina.db")
    assert not report.is_healthy
    assert [check.name for check in report.failures] == ["schema.current"]
    assert "4" in report.failures[0].detail


def test_a_full_volume_is_reported_as_unhealthy(
    connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(
        shutil, "disk_usage", lambda path: shutil._ntuple_diskusage(1, 1, MIN_FREE_BYTES // 2)
    )
    report = healthy(connection, clock, tmp_path / "marina.db")
    assert [check.name for check in report.failures] == ["disk.free"]


def test_foreign_keys_off_is_reported(
    connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path
):
    connection.execute("PRAGMA foreign_keys = OFF")
    report = healthy(connection, clock, tmp_path / "marina.db")
    assert [check.name for check in report.failures] == ["database.foreign_keys"]


def test_the_healthcheck_command_exits_healthy_on_a_seeded_database(tmp_path: Path):
    db = tmp_path / "marina.db"
    ok(["demo", "seed"], db=db)
    status, output = invoke(["healthcheck"], db=db)
    assert status == 0
    assert "FAILED" not in output


def test_a_database_named_without_its_folder_is_healthy(
    connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path, monkeypatch
):
    """The README starts with ./marina.db, and the office runs from that folder."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "desk.db").touch()
    assert healthy(connection, clock, Path("desk.db")).is_healthy


def test_the_healthcheck_command_exits_negative_when_a_check_fails(tmp_path: Path, monkeypatch):
    """The exit status is what Docker and a cron mailer read, so it is tested."""
    db = tmp_path / "marina.db"
    ok(["demo", "seed"], db=db)
    broken = HealthReport(checks=(Check("disk.free", False, "only 3 MB free"),))
    monkeypatch.setattr("sliphaven.cli.cmd_observability.check_health", lambda *a, **k: broken)
    status, output = invoke(["healthcheck"], db=db)
    assert status == 2
    assert "disk.free" in output and "FAILED" in output


def test_metrics_read_the_marina_as_it_stands(connection: sqlite3.Connection, clock: FixedClock):
    samples = {
        sample.name: sample.value for sample in collect_metrics(connection, today=clock.today())
    }
    assert samples["berths"] == 0
    assert samples["occupancy_ratio"] == 0.0
    assert samples["schema_version"] == load_migrations()[-1].version


def test_the_exposition_names_every_metric_once(connection: sqlite3.Connection, clock: FixedClock):
    body = render_prometheus(collect_metrics(connection, today=date(2026, 6, 1)))
    lines = body.splitlines()
    families = [line.split()[2] for line in lines if line.startswith("# HELP ")]
    assert len(families) == len(set(families)) == 12
    for family in families:
        assert f"# TYPE {family} " in body
        assert any(line.startswith(f"{family} ") for line in lines)


def test_metrics_reach_a_file_the_exporter_can_read(tmp_path: Path):
    db = tmp_path / "marina.db"
    target = tmp_path / "sliphaven.prom"
    ok(["demo", "seed"], db=db)
    ok(["metrics", "--out", str(target)], db=db)
    body = target.read_text(encoding="utf-8")
    assert "sliphaven_berths 6" in body
    assert body.endswith("\n")


def test_no_dsn_means_no_reporting():
    assert install_error_tracking({}) is False
    assert install_error_tracking({DSN_VARIABLE: "   "}) is False


def test_a_dsn_without_the_client_says_so(monkeypatch: pytest.MonkeyPatch):
    """A DSN with no client installed is a configuration to hear about.

    The import is blocked here rather than relying on the client being absent from
    the environment: the extra is installed on some machines and not on others, and
    a test that passes on one and fails on the other is not a test of this rule.
    """
    import builtins

    real_import = builtins.__import__

    def blocked(name: str, *args: object, **kwargs: object):
        if name == "sentry_sdk":
            raise ImportError("no client on this machine")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(RuntimeError) as caught:
        install_error_tracking({DSN_VARIABLE: "https://key@sentry.invalid/1"})
    assert "observability" in str(caught.value)


def test_the_healthcheck_does_not_create_the_database_it_checks(tmp_path: Path):
    """A healthcheck that creates an empty marina reports it as healthy.

    Docker runs this on every container start, so a missing mount would be
    reported as a working marina with no berths in it.
    """
    db = tmp_path / "not-created" / "marina.db"
    status, output = invoke(["healthcheck"], db=db)
    assert status == 2
    assert "database.reachable" in output and "FAILED" in output
    assert not db.exists(), "the healthcheck created the database it was asked to check"
    assert not db.parent.exists(), "the healthcheck created the directory too"


class Client:
    """A stand-in for the reporting client, refusing one option it does not know."""

    def __init__(self, rejected: str | None = None) -> None:
        self.rejected = rejected
        self.calls: list[dict[str, object]] = []

    def init(self, **options: object) -> None:
        self.calls.append(dict(options))
        if self.rejected is not None and self.rejected in options:
            raise TypeError(f"Unknown option '{self.rejected}'")


def test_an_option_the_client_does_not_know_is_dropped_and_the_rest_is_used() -> None:
    """A newer client removed an option; the operator still gets reports."""
    client = Client(rejected="send_default_pii")
    used = start_client(
        client,
        "https://key@example.invalid/1",
        {"environment": "production", "traces_sample_rate": 0.0, "send_default_pii": False},
    )
    assert "send_default_pii" not in used
    assert client.calls[-1]["environment"] == "production"
    assert client.calls[-1]["dsn"] == "https://key@example.invalid/1"


def test_a_client_that_accepts_everything_is_started_once() -> None:
    client = Client()
    used = start_client(client, "https://key@example.invalid/1", {"environment": "staging"})
    assert used == {"environment": "staging"}
    assert len(client.calls) == 1


def test_an_error_that_names_no_option_is_not_swallowed() -> None:
    class Broken(Client):
        def init(self, **options: object) -> None:
            raise TypeError("init() got an unexpected keyword argument 'dsn'")

    with pytest.raises(TypeError, match="unexpected keyword"):
        start_client(Broken(), "https://key@example.invalid/1", {"environment": "production"})
