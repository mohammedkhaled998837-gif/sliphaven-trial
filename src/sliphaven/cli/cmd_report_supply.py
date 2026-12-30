"""The buying side of the shelf: who delivers, and what a line has come to cost."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.price_trend import build_price_trend
from sliphaven.domain.reports.suppliers import build_supplier_report


def attach(group: click.Group) -> None:
    """Attach the buying reports to the report group the other module created."""
    group.add_command(supplier_reliability)
    group.add_command(store_prices)


@click.command("supplier-reliability")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def supplier_reliability(context: AppContext, start: date, end: date) -> None:
    """Which suppliers deliver, and which ones leave the yard waiting.

    An order that takes eleven days is not a problem on its own: it is a problem when the same
    supplier takes eleven days every time and the office keeps ordering from them because the
    catalogue is convenient. The page the office reads before placing the Friday order, slowest
    average first, with the orders still open and the ones that arrived in pieces.
    """
    found = build_supplier_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["supplier", "placed", "arrived", "average", "open", "part in", "cancelled"],
            [
                [
                    row.name,
                    str(row.placed),
                    str(row.arrived),
                    f"{row.average_days:g}",
                    str(row.open_now),
                    str(row.part_delivered),
                    str(row.cancelled),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.placed} order(s) from {found.suppliers} supplier(s),"
        f" {found.open_now} still open, the worst average {found.slowest} day(s)"
        if found.rows
        else f"nothing was ordered between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "suppliers": found.suppliers,
            "placed": found.placed,
            "open_now": found.open_now,
            "slowest_days": found.slowest,
            "by_supplier": [
                {
                    "id": row.supplier_id,
                    "name": row.name,
                    "placed": row.placed,
                    "arrived": row.arrived,
                    "open_now": row.open_now,
                    "cancelled": row.cancelled,
                    "part_delivered": row.part_delivered,
                    "average_days": row.average_days,
                    "reliable": row.reliable,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-prices")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def store_prices(context: AppContext, start: date, end: date) -> None:
    """What each line cost month by month, and which ones are climbing.

    A fender that cost nine pounds in spring costs eleven by autumn, and the yard finds out when
    the season's spend is twice last year's with nothing to show for it. The price of a line is what
    each delivery actually paid, not one number, and a line that has climbed is a line to re-price
    on the tariff before the margin quietly goes.
    """
    found = build_price_trend(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["code", "name", "first", "last", "change", "months"],
            [
                [
                    row.item.code,
                    row.item.name,
                    str(row.first),
                    str(row.last),
                    f"{row.change_bps / 100:+g}%",
                    str(len(row.months)),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} line(s) came in, {found.climbed} climbed,"
        f" the worst {found.worst_bps / 100:+g}%"
        if found.rows
        else f"nothing came onto the shelf between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "climbed": found.climbed,
            "worst_bps": found.worst_bps,
            "lines": [
                {
                    "code": row.item.code,
                    "name": row.item.name,
                    "first_cents": row.first.cents,
                    "last_cents": row.last.cents,
                    "change_cents": row.change_cents,
                    "change_bps": row.change_bps,
                    "months": [
                        {
                            "month": month.month,
                            "quantity": month.quantity_milli / 1000,
                            "unit_cost_cents": month.unit_cost.cents,
                        }
                        for month in row.months
                    ],
                }
                for row in found.rows
            ],
        },
        body,
    )
