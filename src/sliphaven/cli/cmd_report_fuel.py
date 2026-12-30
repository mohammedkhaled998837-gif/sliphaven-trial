"""What is in the tanks, and what the pump took."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.fuel import (
    build_customer_report,
    build_dip_report,
    build_fuel_losses,
    build_fuel_sales,
    build_fuel_stock,
    build_fuel_trend,
    build_margin_report,
    build_price_history,
)
from sliphaven.money import Money


@click.command("fuel-stock")
@click.pass_obj
def fuel_stock(context: AppContext) -> None:
    """What is in the tanks, at what it cost and at what it sells, and which to fill.

    The figure the dock asks for before a bank holiday: how many litres are on the yard, what they
    are worth, and which tank will run dry before the next delivery.
    """
    found = build_fuel_stock(context.connection, context.clock)
    body = (
        table(
            ["code", "grade", "in the tank", "worth", "margin"],
            [
                [
                    row.tank.code,
                    row.tank.grade.replace("_", " "),
                    f"{row.tank.litres:g} / {row.tank.capacity:g} L"
                    + (" (fill)" if row.below_half else ""),
                    str(row.worth),
                    str(row.margin),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.litres:g} litres in the tanks, {found.worth} of fuel, {found.margin} of margin"
        if found.rows
        else "the dock has no tanks"
    )
    context.emit(
        {
            "count": found.count,
            "litres": found.litres,
            "worth_cents": found.worth.cents,
            "margin_cents": found.margin.cents,
            "low": [row.tank.code for row in found.low],
            "tanks": [
                {
                    "code": row.tank.code,
                    "grade": row.tank.grade,
                    "litres": row.tank.litres,
                    "worth_cents": row.worth.cents,
                    "retail_cents": row.retail.cents,
                    "fill": row.below_half,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-sales")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_sales(context: AppContext, start: date, end: date) -> None:
    """The sales off the dock in a window, with what they took and what the litre made.

    The pump's own profit and loss: the litres sold, the money taken, the cost of what went out of
    the tank, and how much of the trade was written against a boat rather than paid at the pump.
    """
    found = build_fuel_sales(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["on", "tank", "litres", "taken", "margin", "to"],
            [
                [
                    row.movement.moved_on.isoformat(),
                    row.tank_code,
                    f"{row.movement.litres:g}",
                    str(row.taken),
                    str(row.margin),
                    "boat" if row.movement.contract_id or row.movement.berth_id else "pump",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} sale(s), {found.litres:g} litres, {found.taken} taken, "
        f"{found.margin} of it margin; {found.to_boats} on a boat's account"
        if found.rows
        else f"nothing was sold off the dock between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "litres": found.litres,
            "taken_cents": found.taken.cents,
            "margin_cents": found.margin.cents,
            "to_boats": found.to_boats,
            "sales": [
                {
                    "on": row.movement.moved_on.isoformat(),
                    "tank": row.tank_code,
                    "litres": row.movement.litres,
                    "taken_cents": row.taken.cents,
                    "margin_cents": row.margin.cents,
                    "contract": row.movement.contract_id,
                    "berth": row.movement.berth_id,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-dips")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_dips(context: AppContext, start: date, end: date) -> None:
    """What the dipstick found in a window, and which way the gauges are wrong.

    A gauge that reads high all season is fuel the yard paid for and never sold, and the dips are
    the only record of it. A tank dipped up more often than down is a gauge reading low, which
    flatters the stock and hides the loss somewhere else; a tank dipped down every time is fuel
    going missing between the delivery and the pump.
    """
    found = build_dip_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["tank", "dips", "up", "down", "net"],
            [
                [
                    row.tank_code,
                    str(row.dips),
                    f"{row.up:+g}",
                    f"{row.down:g}",
                    f"{row.net_milli / 1000:+g}",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.dips} dip(s) on {found.tanks} tank(s),"
        f" net {found.net_milli / 1000:+g} litre(s)"
        if found.rows
        else f"nobody dipped a tank between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "dips": found.dips,
            "tanks": found.tanks,
            "net_litres": found.net_milli / 1000,
            "by_tank": [
                {
                    "tank": row.tank_code,
                    "dips": row.dips,
                    "up_litres": row.up,
                    "down_litres": row.down,
                    "net_litres": row.net_milli / 1000,
                }
                for row in found.rows
            ],
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the two fuel reports to the report group the other module created."""
    group = root.commands.get("report")
    if not isinstance(group, click.Group):
        raise RuntimeError("the report group has to be registered before the fuel reports")
    group.add_command(fuel_stock)
    group.add_command(fuel_sales)
    group.add_command(fuel_losses)
    group.add_command(fuel_margin)
    group.add_command(fuel_customers)
    group.add_command(fuel_trend)
    group.add_command(fuel_prices)
    group.add_command(fuel_dips)


@click.command("fuel-losses")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_losses(context: AppContext, start: date, end: date) -> None:
    """What the dock lost in a window: written off, and found short at a dip.

    Fuel that went on the ground and fuel the gauge never had are the same money, and both leave a
    movement with a reason on it. A dock that never reads them blames the supplier for a tank that
    leaks, and the leak gets worse while the argument runs.
    """
    found = build_fuel_losses(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["on", "tank", "kind", "litres", "worth", "note"],
            [
                [
                    row.movement.moved_on.isoformat(),
                    row.tank_code,
                    row.movement.kind,
                    f"{row.litres:g}",
                    str(row.worth),
                    row.movement.note or "-",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} loss(es), {found.litres:g} litres worth {found.worth}: "
        f"{found.written_off} written off, {found.dipped_short} dipped short"
        if found.rows
        else f"nothing came off the dock short between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "litres": found.litres,
            "worth_cents": found.worth.cents,
            "written_off": found.written_off,
            "dipped_short": found.dipped_short,
            "losses": [
                {
                    "on": row.movement.moved_on.isoformat(),
                    "tank": row.tank_code,
                    "kind": row.movement.kind,
                    "litres": row.litres,
                    "worth_cents": row.worth.cents,
                    "note": row.movement.note or None,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-margin")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_margin(context: AppContext, start: date, end: date) -> None:
    """What each tank made in a window, best margin first.

    The figure that decides the pump price: what the average litre made on each tank, beside what
    the supplier charged for it. A tank making pennies a litre is one being filled at last month's
    price.
    """
    found = build_margin_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["tank", "sales", "litres", "taken", "cost", "margin", "a litre"],
            [
                [
                    row.tank_code,
                    str(row.sales),
                    f"{row.litres:g}",
                    str(row.taken),
                    str(row.cost),
                    str(row.margin),
                    str(row.per_litre),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.litres:g} litres, {found.taken} taken, {found.margin} of margin"
        if found.rows
        else f"nothing was sold off the dock between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "litres": found.litres,
            "taken_cents": found.taken.cents,
            "margin_cents": found.margin.cents,
            "tanks": [
                {
                    "tank": row.tank_code,
                    "sales": row.sales,
                    "litres": row.litres,
                    "taken_cents": row.taken.cents,
                    "cost_cents": row.cost.cents,
                    "margin_cents": row.margin.cents,
                    "per_litre_cents": row.per_litre.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-customers")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_customers(context: AppContext, start: date, end: date) -> None:
    """What each boat took off the dock in a window, dearest first.

    A pump whose trade is mostly on accounts is a credit line as much as a fuel dock, and the share
    of the litres that went on a boat's bill is the figure the office argues about when an owner
    disputes a season's charges.
    """
    found = build_customer_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["owner", "sales", "litres", "taken", "margin"],
            [
                [
                    row.owner_name,
                    str(row.sales),
                    f"{row.litres:g}",
                    str(row.taken),
                    str(row.margin),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} boat(s), {found.litres:g} of {found.pump_litres:g} litres "
        f"({found.share_of_pump:.0%}) on an account, {found.taken} billed"
        if found.rows
        else f"no boat took fuel on an account between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "litres": found.litres,
            "pump_litres": found.pump_litres,
            "share_of_pump": round(found.share_of_pump, 4),
            "taken_cents": found.taken.cents,
            "boats": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_name,
                    "sales": row.sales,
                    "litres": row.litres,
                    "taken_cents": row.taken.cents,
                    "margin_cents": row.margin.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-trend")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_trend(context: AppContext, start: date, end: date) -> None:
    """The pump month by month: litres, money taken and what the litre made.

    A price rise shows up here as a month where the litres held and the margin did not, which is the
    argument for moving the pump price before the marina across the road does.
    """
    found = build_fuel_trend(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["month", "litres", "taken", "cost", "margin"],
            [
                [
                    row.month,
                    f"{row.litres:g}",
                    str(row.taken),
                    str(row.cost),
                    str(row.margin),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.litres:g} litres over {found.count} month(s), {found.margin} of margin"
        if found.rows
        else f"nothing was sold off the dock between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "litres": found.litres,
            "margin_cents": found.margin.cents,
            "months": [
                {
                    "month": row.month,
                    "litres": row.litres,
                    "taken_cents": row.taken.cents,
                    "cost_cents": row.cost.cents,
                    "margin_cents": row.margin.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("fuel-prices")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def fuel_prices(context: AppContext, start: date, end: date) -> None:
    """Every change to a tank's cost or pump price in a window, oldest first.

    The supplier moves first and the pump follows a week later, and that week is the margin gone.
    This is the trail of both, so the office can say when diesel moved rather than remember it.
    """
    found = build_price_history(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["day", "tank", "cost", "price", "margin"],
            [
                [
                    row.day,
                    row.tank_code,
                    "-"
                    if row.cost_cents_per_litre is None
                    else str(Money(row.cost_cents_per_litre)),
                    "-"
                    if row.price_cents_per_litre is None
                    else str(Money(row.price_cents_per_litre)),
                    "-" if row.margin_cents is None else str(Money(row.margin_cents)),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} price change(s)"
        if found.rows
        else f"no price changed between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "changes": [
                {
                    "on": row.day,
                    "tank": row.tank_code,
                    "cost_cents_per_litre": row.cost_cents_per_litre,
                    "price_cents_per_litre": row.price_cents_per_litre,
                    "margin_cents": row.margin_cents,
                }
                for row in found.rows
            ],
        },
        body,
    )
