"""The desk's own report: what came in, on which day, by which method."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.takings import (
    build_takings,
    takings_by_dock,
    takings_series,
)
from sliphaven.money import Money


@report.command("takings-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def takings_trend(context: AppContext, months: int) -> None:
    """What the desk took each month, method by method.

    A month on its own answers what came in; the series answers whether the desk is taking less
    than it did, which is the question a season asks in its last weeks.
    """
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = takings_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    methods = sorted({name for _label, found in series for name in found.methods})
    body = table(
        ["month", *methods, "total"],
        [
            [
                label,
                *(str(found.by_method().get(name, Money.zero())) for name in methods),
                str(found.total),
            ]
            for label, found in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "by_method_cents": {
                        name: amount.cents for name, amount in found.by_method().items()
                    },
                    "total_cents": found.total.cents,
                    "count": found.count,
                }
                for label, found in series
            ]
        },
        body,
    )


@report.command("dock-takings")
@period_options
@click.pass_obj
def dock_takings(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """What each dock paid in, by method, over a window.

    A payment settles an invoice, the invoice belongs to a contract, and the contract sits on a
    berth of a dock: that chain is the only honest way to say which pontoon paid. A short stay
    lands under the berth it used.
    """
    period = period_from_options(month, start, end)
    rows = takings_by_dock(context.connection, period)
    methods = sorted({name for dock in rows for name in dock.by_method})
    body = (
        table(
            ["dock", "payments", *(methods), "total"],
            [
                [
                    dock.dock_name,
                    str(dock.count),
                    *(str(dock.by_method.get(name, Money.zero())) for name in methods),
                    str(dock.total),
                ]
                for dock in rows
            ],
        )
        if rows
        else "no payment was recorded in that window"
    )
    total = Money.sum(dock.total for dock in rows)
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "methods": methods,
            "docks": [
                {
                    "dock": dock.dock_name,
                    "count": dock.count,
                    "by_method_cents": {
                        name: amount.cents for name, amount in dock.by_method.items()
                    },
                    "total_cents": dock.total.cents,
                }
                for dock in rows
            ],
            "total_cents": total.cents,
        },
        body + f"\n{total} taken across {len(rows)} dock(s)",
    )


@report.command("takings")
@period_options
@click.pass_obj
def takings(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Payments received, day by day, split by the method they came in.

    The cash report says where the marina stands; this says what happened at the
    desk, so the drawer and the bank slip can be checked against it. ``--month`` or
    ``--from``/``--to`` choose the window, and the last row is the total.
    """
    period = period_from_options(month, start, end)
    found = build_takings(context.connection, period)
    methods = found.methods
    taken_back = found.reversed_by_method()
    rows = [
        [
            day.day.isoformat(),
            *(str(day.by_method.get(method, Money.zero())) for method in methods),
            str(day.reversed_total),
            str(day.net),
        ]
        for day in found.rows
    ]
    if rows:
        rows.append(
            [
                "total",
                *(str(found.by_method()[method]) for method in methods),
                str(found.reversed_total),
                str(found.net),
            ]
        )
    body = (
        table(["day", *methods, "taken back", "net"], rows)
        if rows
        else "no payment was recorded in that window"
    )
    footer = (
        f"{period.start.isoformat()} to {period.end.isoformat()}: "
        f"{found.count} payment(s) over {found.days} day(s), {found.total} in total"
    )
    if found.reversed_total.cents > 0:
        footer += f"; {found.reversed_total} of it taken back, {found.net} kept"
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "methods": list(methods),
            "days": [
                {
                    "day": day.day.isoformat(),
                    "count": day.count,
                    "total_cents": day.total.cents,
                    "by_method_cents": {
                        method: amount.cents for method, amount in day.by_method.items()
                    },
                }
                for day in found.rows
            ],
            "by_method_cents": {
                method: amount.cents for method, amount in found.by_method().items()
            },
            "count": found.count,
            "total_cents": found.total.cents,
            "reversed_cents": found.reversed_total.cents,
            "net_cents": found.net.cents,
            "reversed_by_method_cents": {
                method: amount.cents for method, amount in taken_back.items()
            },
        },
        body + "\n" + footer,
    )
