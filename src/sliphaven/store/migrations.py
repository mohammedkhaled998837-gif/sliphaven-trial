"""Append-only schema migrations.

Migrations are numbered SQL files shipped inside the package. The registry
refuses a gap, a duplicate number, or a database whose applied set is not a
prefix of the files, because a schema that skipped a step is worse than one
that refused to open. Each file is applied in its own transaction together with
the row that records it, so a failed migration leaves nothing behind.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib import resources

from sliphaven.clock import Clock
from sliphaven.errors import StorageError
from sliphaven.store.connection import transaction

_SQL_PACKAGE = "sliphaven.store.sql"
_NAME_PATTERN = re.compile(r"^(?P<version>[0-9]{4})_(?P<name>[a-z0-9_]+)\.sql$")

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    """Read every migration shipped with the package, in version order."""
    found: list[Migration] = []
    for entry in resources.files(_SQL_PACKAGE).iterdir():
        match = _NAME_PATTERN.match(entry.name)
        if match is None:
            continue
        found.append(
            Migration(
                version=int(match.group("version")),
                name=match.group("name"),
                sql=entry.read_text(encoding="utf-8"),
            )
        )
    found.sort(key=lambda migration: migration.version)
    _check_contiguous(found)
    return found


def _check_contiguous(migrations: Sequence[Migration]) -> None:
    if not migrations:
        raise StorageError("no migrations were found in the package")
    versions = [migration.version for migration in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise StorageError("migrations must be numbered from 1 without gaps", found=versions)


def split_statements(script: str) -> list[str]:
    """Split a SQL script into complete statements.

    ``sqlite3.executescript`` would commit the transaction Sliphaven opened,
    which is exactly what a migration must not do. Splitting on
    ``complete_statement`` keeps trigger bodies and string literals intact.
    """
    statements: list[str] = []
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            statement = pending.strip()
            if statement:
                statements.append(statement)
            pending = ""
    leftover = pending.strip()
    if leftover and not leftover.startswith("--"):
        raise StorageError("a migration ends with an incomplete statement", tail=leftover[:120])
    return statements


def applied_versions(connection: sqlite3.Connection) -> list[int]:
    connection.execute(_CREATE_TABLE)
    rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
    return [int(row["version"]) for row in rows]


def apply_migrations(
    connection: sqlite3.Connection,
    *,
    clock: Clock,
    migrations: Iterable[Migration] | None = None,
) -> list[int]:
    """Apply every pending migration; return the versions applied by this call."""
    plan = list(migrations) if migrations is not None else load_migrations()
    _check_contiguous(plan)
    already = applied_versions(connection)
    if already != list(range(1, len(already) + 1)):
        raise StorageError("the recorded migration set has a gap", applied=already)
    if len(already) > len(plan):
        raise StorageError(
            "the database is newer than this build", database=len(already), build=len(plan)
        )
    applied: list[int] = []
    for migration in plan[len(already) :]:
        with transaction(connection):
            for statement in split_statements(migration.sql):
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (migration.version, migration.name, clock.now().isoformat()),
            )
        applied.append(migration.version)
    return applied
