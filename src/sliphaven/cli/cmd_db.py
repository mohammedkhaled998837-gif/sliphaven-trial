"""Database lifecycle: migrate, check, back up and restore."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.integrity import run_checks
from sliphaven.errors import PartialResult, StorageError
from sliphaven.store.connection import connect
from sliphaven.store.migrations import applied_versions, apply_migrations


@click.group()
def db() -> None:
    """Create, migrate, verify, back up and restore the database."""


def register(root: click.Group) -> None:
    root.add_command(db)


@db.command("migrate")
@click.pass_obj
def migrate(context: AppContext) -> None:
    """Apply any migrations this build ships."""
    applied = apply_migrations(context.connection, clock=context.clock)
    context.emit(
        {"applied": applied, "version": applied_versions(context.connection)[-1]},
        f"applied {len(applied)} migration(s); schema at version "
        f"{applied_versions(context.connection)[-1]}",
    )


@db.command("check")
@click.pass_obj
def check(context: AppContext) -> None:
    """Run SQLite's integrity check and report the schema version."""
    result = context.connection.execute("PRAGMA integrity_check").fetchone()[0]
    version = applied_versions(context.connection)[-1]
    payload = {
        "integrity": result,
        "schema_version": version,
        "path": str(context.settings.db_path),
    }
    context.emit(payload, f"integrity: {result}\nschema version: {version}")


@db.command("verify")
@click.pass_obj
def verify(context: AppContext) -> None:
    """Check the rules that span tables: ledger, occupancy, invoice totals."""
    report = run_checks(context.connection)
    rows = [[finding.check, str(len(finding.rows)), finding.summary] for finding in report.findings]
    if report.is_clean:
        context.emit(
            {"clean": True, "checks": report.checks_run},
            f"{report.checks_run} checks, no findings",
        )
        return
    body = table(["check", "rows", "rule"], rows)
    context.emit(
        {
            "clean": False,
            "checks": report.checks_run,
            "findings": [
                {"check": finding.check, "rows": list(finding.rows)} for finding in report.findings
            ],
        },
        body + f"\n{report.row_count} row(s) break {len(report.findings)} rule(s)",
    )
    raise PartialResult(
        "the database breaks a rule that spans tables",
        checks=len(report.findings),
        rows=report.row_count,
    )


@db.command("backup")
@click.argument("destination", type=click.Path(path_type=str))
@click.pass_obj
def backup(context: AppContext, destination: str) -> None:
    """Write a consistent copy of the database to DESTINATION."""
    target = Path(destination).expanduser()
    if target.exists():
        raise StorageError("refusing to overwrite an existing backup", path=str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    copy = sqlite3.connect(str(target))
    try:
        context.connection.backup(copy)
    finally:
        copy.close()
    os.chmod(target, 0o600)
    integrity = _integrity(target)
    context.emit(
        {"path": str(target), "bytes": target.stat().st_size, "integrity": integrity},
        f"backup written to {target} ({target.stat().st_size} bytes), integrity {integrity}",
    )


@db.command("restore")
@click.argument("source", type=click.Path(path_type=str))
@click.option("--yes", is_flag=True, help="Replace the current database without asking.")
@click.pass_obj
def restore(context: AppContext, source: str, yes: bool) -> None:
    """Replace the database with the copy at SOURCE after checking it."""
    origin = Path(source).expanduser()
    if not origin.exists():
        raise StorageError("that backup does not exist", path=str(origin))
    integrity = _integrity(origin)
    if integrity != "ok":
        raise StorageError(
            "that backup failed its integrity check", path=str(origin), integrity=integrity
        )
    if not yes:
        raise StorageError(
            "restoring replaces the current database; pass --yes to confirm",
            path=str(origin),
        )
    target = context.settings.db_path
    context.close()
    copy = sqlite3.connect(str(origin))
    destination = connect(target)
    try:
        copy.backup(destination)
    finally:
        copy.close()
        destination.close()
    os.chmod(target, 0o600)
    context.emit(
        {"restored_from": str(origin), "path": str(target), "integrity": integrity},
        f"restored {target} from {origin}",
    )


def _integrity(path: Path) -> str:
    handle = sqlite3.connect(str(path))
    try:
        return str(handle.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        handle.close()


@db.command("versions")
@click.pass_obj
def versions(context: AppContext) -> None:
    """List the migrations recorded in this database."""
    rows = context.connection.execute(
        "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    body = table(
        ["version", "name", "applied"],
        [[str(row["version"]), row["name"], row["applied_at"]] for row in rows],
    )
    context.emit(
        {"versions": [{"version": row["version"], "name": row["name"]} for row in rows]},
        body,
    )
