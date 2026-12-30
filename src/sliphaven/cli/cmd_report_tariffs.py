"""How the marina's own prices have moved."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, listing, percent
from sliphaven.cli.report_group import report


@report.command("tariffs")
@click.option("--class", "berth_class", default=None, help="Only this berth class.")
@click.pass_obj
def tariffs(context: AppContext, berth_class: str | None) -> None:
    """Every tariff in the order it took effect, with what it replaced.

    A tariff changes every bill at once, and the office usually makes that decision from memory.
    This is the record: the price, the day it started and what moved from the one before it.
    """
    from sliphaven.domain.reports.tariffs import build_tariff_history

    found = build_tariff_history(context.connection)
    rows = [
        row for row in found.rows if berth_class is None or row.berth_class.value == berth_class
    ]
    body = listing(
        ["class", "season", "unit", "code", "from", "price", "change", "share"],
        [
            [
                row.berth_class.value,
                row.season.value,
                row.unit.value,
                row.code,
                row.effective_from.isoformat(),
                str(row.amount),
                str(row.change),
                percent(row.share) if row.previous is not None else "-",
            ]
            for row in rows
        ],
        "no tariff has been set",
        footer=(f"{len(rows)} tariff(s), {len(found.rises)} rise(s), {len(found.cuts)} cut(s)"),
    )
    context.emit(
        {
            "count": len(rows),
            "rises": len(found.rises),
            "cuts": len(found.cuts),
            "tariffs": [
                {
                    "code": row.code,
                    "class": row.berth_class.value,
                    "season": row.season.value,
                    "unit": row.unit.value,
                    "amount_cents": row.amount.cents,
                    "effective_from": row.effective_from.isoformat(),
                    "change_cents": row.change.cents,
                    "share": str(row.share),
                }
                for row in rows
            ],
        },
        body,
    )
