"""Importing next season's prices from the spreadsheet the office already keeps.

A marina's prices live in a sheet long before they live in the book: the office types the season's
rates, checks them against last year and sends the file round. The importer takes that file and
writes one rate plan revision per row, so the sheet and the book say the same thing.

A row naming a plan that is not on file is refused rather than created: a new tariff is a decision
about the season, and a typo in a code should not quietly become a price.
"""

from __future__ import annotations

import sqlite3
from decimal import InvalidOperation
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import parse_day, read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.domain.pricing.revision import revise_plan
from sliphaven.errors import NotFoundError, SliphavenError, ValidationError
from sliphaven.money import Money
from sliphaven.store.repositories.rate_plans import RatePlanRepository

COLUMNS = ("code", "amount", "effective_from")


def _money(text: str) -> Money:
    """A price from the sheet, in the money the rest of the book uses."""
    try:
        return Money.parse(text.strip())
    except (ValidationError, InvalidOperation) as wrong:
        raise ValidationError("that is not an amount", given=text) from wrong


def import_tariffs(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Revise one rate plan per row, all of them or none."""
    plans = RatePlanRepository(connection, clock)
    return run_import(
        connection,
        kind="tariff",
        dry_run=dry_run,
        work=lambda: _apply_rows(connection, clock, plans, path, actor),
    )


def _apply_rows(
    connection: sqlite3.Connection,
    clock: Clock,
    plans: RatePlanRepository,
    path: Path,
    actor: str,
) -> tuple[list[str], list[RowFailure], int]:
    """The row loop: one revision per row, refusals collected rather than raised."""
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        line = row.line
        code = (row.values.get("code") or "").strip()
        try:
            if not code:
                raise ValidationError("a tariff row needs the plan code")
            plan = plans.find_by_code(code)
            if plan is None:
                raise NotFoundError("no rate plan with that code", code=code)
            amount = _money(row.values.get("amount") or "")
            effective_from = parse_day(row.values.get("effective_from") or "")
            revise_plan(
                connection,
                clock,
                plan.code,
                amount=amount,
                effective_from=effective_from,
                actor=actor,
            )
            created.append(plan.code)
        except SliphavenError as refused:
            failures.append(RowFailure(line=line, code=refused.code, reason=refused.message))
        except (ValidationError, InvalidOperation) as wrong:
            failures.append(RowFailure(line=line, code="input.invalid", reason=str(wrong)))
    return created, failures, skipped
