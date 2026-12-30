"""One month's billing split by dock: which pontoon earns and which one owes."""

from __future__ import annotations

from sliphaven.cli.kit import AppContext, listing
from sliphaven.domain.reports.collections import (
    collections_by_dock,
    dock_collection_series,
)
from sliphaven.money import Money
from sliphaven.periods import DateRange


def print_by_dock(context: AppContext, period: DateRange, months: int) -> None:
    """Print the month by dock, largest amount still owed first."""
    if months > 1:
        _print_dock_series(context, period, months)
        return
    docks = collections_by_dock(context.connection, period)
    body = listing(
        ["dock", "invoices", "billed", "collected", "still owed"],
        [
            [
                dock.dock_name,
                str(dock.invoices),
                str(dock.billed),
                str(dock.collected),
                str(dock.still_owed),
            ]
            for dock in docks
        ],
        "no invoice was raised for that month",
    )
    owed = Money.sum(dock.still_owed for dock in docks)
    footer = f"{period.start.strftime('%Y-%m')}: {len(docks)} dock(s), {owed} still owed"
    context.emit(
        {
            "month": period.start.strftime("%Y-%m"),
            "docks": [
                {
                    "dock": dock.dock_name,
                    "invoices": dock.invoices,
                    "billed_cents": dock.billed.cents,
                    "collected_cents": dock.collected.cents,
                    "still_owed_cents": dock.still_owed.cents,
                }
                for dock in docks
            ],
            "still_owed_cents": owed.cents,
        },
        body + "\n" + footer,
    )


def _print_dock_series(context: AppContext, period: DateRange, months: int) -> None:
    """The dock split repeated backwards: whether a pontoon is getting worse."""
    series = dock_collection_series(context.connection, ending=period, months=months)
    names = sorted({dock.dock_name for _label, docks in series for dock in docks})
    body = listing(
        ["month", *(names), "total"],
        [
            [
                label,
                *(
                    str(next((d.still_owed for d in docks if d.dock_name == name), Money.zero()))
                    for name in names
                ),
                str(Money.sum(dock.still_owed for dock in docks)),
            ]
            for label, docks in series
        ],
        "no invoice was raised in that window",
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "docks": names,
            "months": [
                {
                    "month": label,
                    "by_dock_cents": {
                        name: next((d.still_owed.cents for d in docks if d.dock_name == name), 0)
                        for name in names
                    },
                }
                for label, docks in series
            ],
        },
        body,
    )
