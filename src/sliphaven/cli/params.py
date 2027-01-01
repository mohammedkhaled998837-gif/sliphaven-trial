"""Click parameter types for the values Sliphaven parses strictly.

Click's own number types would accept a float for money, which is exactly the
thing the domain refuses. These types convert at the edge and report the
domain's own message, so a bad amount fails before any command runs.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, TypeVar

import click

from sliphaven.errors import SliphavenError, ValidationError
from sliphaven.lengths import parse_metres
from sliphaven.money import Money
from sliphaven.periods import DateRange, parse_date, parse_month


class _StrictType(click.ParamType[object]):
    def convert(self, value: Any, param: click.Parameter | None, ctx: click.Context | None) -> Any:
        if not isinstance(value, str):
            return value
        try:
            return self.parse(value)
        except SliphavenError as error:
            self.fail(error.message, param, ctx)

    def parse(self, value: str) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError


class MoneyParam(_StrictType):
    name = "money"

    def parse(self, value: str) -> Money:
        return Money.parse(value)


class MetresParam(_StrictType):
    name = "metres"

    def parse(self, value: str) -> int:
        return parse_metres(value)


class DateParam(_StrictType):
    name = "date"

    def parse(self, value: str) -> date:
        return parse_date(value)


class EventDay(DateParam):
    """An actual desk transaction, as opposed to a plan or a report cutoff."""

    def convert(self, value: Any, param: click.Parameter | None, ctx: click.Context | None) -> Any:
        from sliphaven.cli.context import AppContext

        day = super().convert(value, param, ctx)
        app = ctx.find_object(AppContext) if ctx else None
        if app and day and day > app.clock.today():
            self.fail(f"cannot be dated after today ({app.clock.today()})", param, ctx)
        return day


class CsvParam(click.ParamType[list[str]]):
    """A comma separated list of identifiers."""

    name = "csv"

    def convert(
        self, value: Any, param: click.Parameter | None, ctx: click.Context | None
    ) -> list[str]:
        if isinstance(value, list):
            return value
        if not isinstance(value, str):
            self.fail("expected a comma separated list", param, ctx)
        parts = [part.strip() for part in value.split(",") if part.strip()]
        if not parts:
            self.fail("expected at least one value", param, ctx)
        return parts


def money_list(values: Sequence[str]) -> list[Money]:
    return [Money.parse(value) for value in values]


def period_from_options(month: str | None, start: object | None, end: object | None) -> DateRange:
    """One period from either --month or --from/--to, never both."""
    if month is not None:
        if start is not None or end is not None:
            raise ValidationError("pass either --month or --from/--to, not both")
        return parse_month(month)
    if start is None or end is None:
        raise ValidationError("pass --month, or both --from and --to")
    if not isinstance(start, date) or not isinstance(end, date):
        raise ValidationError("--from and --to must be dates")
    return DateRange(start, end)


F = TypeVar("F", bound=Callable[..., Any])


def period_options(command: F) -> F:
    """The three options a period report takes: one month, or a date range."""
    command = click.option(
        "--to", "end", default=None, type=DateParam(), help="Last day, with --from."
    )(command)
    command = click.option(
        "--from", "start", default=None, type=DateParam(), help="First day, with --to."
    )(command)
    return click.option("--month", default=None, help="One month as YYYY-MM.")(command)
