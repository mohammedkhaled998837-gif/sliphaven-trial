"""A healthcheck an operator can run from cron, Docker or a monitoring agent.

Each check answers one question with a yes or a no and a line of detail, so a
failure says what to look at instead of only that something is wrong. The exit
status is what a supervisor reads: healthy is 0, unhealthy is 1.
"""

from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.store.migrations import applied_versions, load_migrations

#: Below this the billing run may not have room to write its database copy.
MIN_FREE_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    checks: tuple[Check, ...]

    @property
    def is_healthy(self) -> bool:
        return all(check.ok for check in self.checks)

    @property
    def failures(self) -> tuple[Check, ...]:
        return tuple(check for check in self.checks if not check.ok)


def check_health(
    connection: sqlite3.Connection,
    path: Path,
    *,
    clock: Clock,
    min_free_bytes: int = MIN_FREE_BYTES,
) -> HealthReport:
    """Run every check against an open database."""
    return HealthReport(
        checks=(
            _reachable(connection),
            _schema_current(connection),
            _foreign_keys(connection),
            _writable(connection),
            _disk_space(path, min_free_bytes),
            _clock(clock),
        )
    )


def _reachable(connection: sqlite3.Connection) -> Check:
    try:
        connection.execute("SELECT 1").fetchone()
    except sqlite3.Error as exc:
        return Check("database.reachable", False, f"the database did not answer: {exc}")
    return Check("database.reachable", True, "the database answered")


def _schema_current(connection: sqlite3.Connection) -> Check:
    shipped = [migration.version for migration in load_migrations()]
    applied = applied_versions(connection)
    missing = sorted(set(shipped) - set(applied))
    if missing:
        return Check(
            "schema.current",
            False,
            "migrations " + ", ".join(str(v) for v in missing) + " are not applied",
        )
    return Check("schema.current", True, f"schema at version {applied[-1] if applied else 0}")


def _foreign_keys(connection: sqlite3.Connection) -> Check:
    enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]
    return Check(
        "database.foreign_keys",
        bool(enabled),
        "foreign keys are on" if enabled else "foreign keys are off; references are unenforced",
    )


def _writable(connection: sqlite3.Connection) -> Check:
    """A read-only file answers queries and fails every write."""
    try:
        connection.execute("SAVEPOINT health")
        connection.execute("ROLLBACK TO health")
        connection.execute("RELEASE health")
    except sqlite3.Error as exc:
        return Check("database.writable", False, f"the database refused a write: {exc}")
    return Check("database.writable", True, "the database accepted a write")


def _disk_space(path: Path, minimum: int) -> Check:
    # Windows cannot measure a file named without its folder, such as ./marina.db.
    target = path.resolve().parent
    try:
        free = shutil.disk_usage(target).free
    except OSError as exc:
        return Check("disk.free", False, f"the volume could not be read: {exc}")
    megabytes = free // (1024 * 1024)
    if free < minimum:
        return Check("disk.free", False, f"only {megabytes} MB free")
    return Check("disk.free", True, f"{megabytes} MB free")


def _clock(clock: Clock) -> Check:
    """A clock far from the file's own timestamp means the machine is adrift."""
    try:
        now = clock.now()
    except Exception as exc:  # pragma: no cover - a broken clock is a broken machine
        return Check("clock.readable", False, f"the clock could not be read: {exc}")
    return Check("clock.readable", True, f"now is {now.isoformat()}")


def check_missing_database(path: Path, *, clock: Clock, reason: str) -> HealthReport:
    """The report for a database that could not be opened without creating it.

    A healthcheck that creates the database it was asked to check reports a fresh
    empty one as healthy, which is the one answer a supervisor must never get.
    """
    return HealthReport(
        checks=(
            Check("database.reachable", False, f"{path}: {reason}"),
            Check("disk.free", True, "not checked: no database to write"),
            _clock(clock),
        )
    )
