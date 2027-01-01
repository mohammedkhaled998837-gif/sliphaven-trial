"""Importing records from a spreadsheet."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.importing.berths import import_berths
from sliphaven.domain.importing.contracts import import_contracts
from sliphaven.domain.importing.owners import import_owners
from sliphaven.domain.importing.payments import import_payments
from sliphaven.domain.importing.readings import import_readings
from sliphaven.domain.importing.result import ImportResult
from sliphaven.domain.importing.vessels import import_vessels
from sliphaven.domain.importing.water import import_water
from sliphaven.errors import PartialResult


@click.group()
def importer() -> None:
    """Bring an existing marina's records in from CSV."""


def register(root: click.Group) -> None:
    root.add_command(importer, name="import")


def _run(
    context: AppContext,
    path: str,
    dry_run: bool,
    importer_function: Callable[..., ImportResult],
) -> None:
    """Run one importer against the file the operator named and print what it did."""
    if importer_function in (import_readings, import_water, import_payments):
        from sliphaven.domain.importing.csv_files import parse_day, read_rows
        from sliphaven.errors import ValidationError

        for row in read_rows(Path(path), ("date",)):
            try:
                day = parse_day(row.values["date"])
            except ValidationError:
                continue  # The importer reports malformed fields beside the other row errors.
            if day > context.clock.today():
                raise ValidationError("a transaction cannot be dated after today", line=row.line)
    _report(
        context,
        importer_function(
            context.connection,
            context.clock,
            Path(path),
            actor=context.require_actor(),
            dry_run=dry_run,
        ),
    )


@importer.command("contracts")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.option("--activate", is_flag=True, help="Put each imported contract in force.")
@click.pass_obj
def contracts(context: AppContext, path: str, dry_run: bool, activate: bool) -> None:
    """Import a season's contracts, resolved against the owners and boats already on file."""
    _report(
        context,
        import_contracts(
            context.connection,
            context.clock,
            Path(path),
            actor=context.require_actor(),
            dry_run=dry_run,
            activate=activate,
        ),
    )


@importer.command("berths")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def berths(context: AppContext, path: str, dry_run: bool) -> None:
    """Import berths from the sheet the yard measured, on the dock each row names."""
    _run(context, path, dry_run, import_berths)


@importer.command("owners")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def owners(context: AppContext, path: str, dry_run: bool) -> None:
    """Import owners from a CSV with a name column."""
    _run(context, path, dry_run, import_owners)


@importer.command("payments")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def payments(context: AppContext, path: str, dry_run: bool) -> None:
    """Import a bank statement, matching each row to an invoice by number."""
    _run(context, path, dry_run, import_payments)


@importer.command("meters")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def meters(context: AppContext, path: str, dry_run: bool) -> None:
    """Import meter readings, attaching each to the agreement on that berth."""
    _run(context, path, dry_run, import_readings)


@importer.command("water")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def water(context: AppContext, path: str, dry_run: bool) -> None:
    """Import water readings, attaching each to the agreement on that berth that day."""
    _run(context, path, dry_run, import_water)


@importer.command("vessels")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def vessels(context: AppContext, path: str, dry_run: bool) -> None:
    """Import vessels from a CSV naming their owner."""
    _run(context, path, dry_run, import_vessels)


@importer.command("tariffs")
@click.option("--file", "path", required=True, type=click.Path(path_type=str))
@click.option("--dry-run", is_flag=True, help="Report what would happen, write nothing.")
@click.pass_obj
def tariffs(context: AppContext, path: str, dry_run: bool) -> None:
    """Import next season's prices, one rate plan revision per row.

    A row naming a plan that is not on file is refused rather than created: a new tariff is a
    decision about the season, and a typo in a code should not quietly become a price.
    """
    from sliphaven.domain.importing.tariffs import import_tariffs

    _run(context, path, dry_run, import_tariffs)


def _report(context: AppContext, result: ImportResult) -> None:
    """Print the outcome, and fail the command when any row was rejected."""
    body = result.summary()
    if result.failures:
        body += "\n" + table(
            ["line", "code", "reason"],
            [[str(failure.line), failure.code, failure.reason] for failure in result.failures],
        )
    payload = result.payload()
    if result.created and result.kind in ("reading", "water reading") and not result.dry_run:
        import json

        missing = context.connection.execute(
            "SELECT count(*) FROM dial_intervals WHERE previous IS NULL "
            "AND id IN (SELECT value FROM json_each(?))",
            (json.dumps(result.created),),
        ).fetchone()[0]
        if missing:
            note = f"No earlier dial for {missing} reading(s), counting from zero."
            payload["note"] = note
            body += "\n" + note
    context.emit(payload, body)
    if result.failures:
        raise PartialResult(result.summary())
