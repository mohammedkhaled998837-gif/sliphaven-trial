"""Trading two boats between two berths, because neither move can happen alone."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_contract import contract_payload
from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.berth_swap import StaySide, SwapSide, swap_contracts, swap_stays
from sliphaven.domain.berth_swap_report import build_trade_report


def register(root: click.Group) -> None:
    """Attach the swap to the berth group the other module created."""
    group = root.commands.get("berth")
    if not isinstance(group, click.Group):
        raise RuntimeError("the berth group has to be registered before its swap")
    group.add_command(swap)
    group.add_command(stay_swap)
    reports = root.commands.get("report")
    if not isinstance(reports, click.Group):
        raise RuntimeError("the report group has to be registered before the berth trades")
    reports.add_command(berth_swaps)
    export.add_command(berth_swaps_export)


def _side_payload(side: SwapSide) -> dict[str, object]:
    payload = contract_payload(side.contract)
    payload.update(
        {
            "vessel_name": side.vessel_name,
            "left_berth_code": side.left_code,
            "took_berth_code": side.took_code,
        }
    )
    return payload


@click.command("swap")
@click.argument("first")
@click.argument("second")
@click.option(
    "--tide", default=0, show_default=True, type=int, help="Tide in mm for the fit check."
)
@click.option("--dry-run", is_flag=True, help="Value both berths without moving either boat.")
@click.pass_obj
def swap(context: AppContext, first: str, second: str, tide: int, dry_run: bool) -> None:
    """Trade the berths of two contracts in one move.

    Two moves one after the other are refused: each boat would have to sit on the berth the other
    still holds. This checks both berths against both boats, then writes the pair together, so the
    yard never holds two boats on one berth because the second check failed.
    """
    traded = swap_contracts(
        context.connection,
        context.clock,
        first,
        second,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    lines = [
        f"{traded.first.vessel_name}: {traded.first.left_code} -> {traded.first.took_code}",
        f"{traded.second.vessel_name}: {traded.second.left_code} -> {traded.second.took_code}",
    ]
    if traded.tide_mm:
        lines.append(f"valued at a tide of {traded.tide_mm} mm")
    if dry_run:
        lines.append("both boats are still where they were (dry run)")
    context.emit(
        {
            "first": _side_payload(traded.first),
            "second": _side_payload(traded.second),
            "tide_mm": traded.tide_mm,
            "dry_run": traded.dry_run,
        },
        "\n".join(lines),
    )


@click.command("berth-swaps")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def berth_swaps(context: AppContext, start: date, end: date) -> None:
    """Every trade of berths in a window, with both boats and both berths."""
    found = build_trade_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["on", "boat", "from", "to", "other boat"],
            [
                [row.day, row.first_vessel, row.first_from, row.first_to, row.second_vessel]
                for row in found.rows
            ],
        )
        + f"\n{found.count} trade(s) over {found.berths} berth(s)"
        if found.rows
        else f"no berth traded hands between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "berths": found.berths,
            "trades": [
                {
                    "on": row.day,
                    "actor": row.actor,
                    "first": {
                        "vessel": row.first_vessel,
                        "from": row.first_from,
                        "to": row.first_to,
                    },
                    "second": {
                        "vessel": row.second_vessel,
                        "from": row.second_from,
                        "to": row.second_to,
                    },
                }
                for row in found.rows
            ],
        },
        body,
    )


@export.command("berth-swaps")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def berth_swaps_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the trades of berths in a window to a sheet the yard can read."""
    found = build_trade_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.day,
            row.first_vessel,
            row.first_from,
            row.first_to,
            row.second_vessel,
            row.second_from,
            row.second_to,
            row.actor,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        ["on", "boat", "from", "to", "other_boat", "other_from", "other_to", "by"],
        rows,
    )
    context.emit(
        {"path": str(path), "trades": len(rows)},
        f"{len(rows)} trade(s) written to {path}",
    )


@click.command("stay-swap")
@click.argument("first")
@click.argument("second")
@click.option(
    "--tide", default=0, show_default=True, type=int, help="Tide in mm for the fit check."
)
@click.option("--dry-run", is_flag=True, help="Value both berths without moving either boat.")
@click.pass_obj
def stay_swap(context: AppContext, first: str, second: str, tide: int, dry_run: bool) -> None:
    """Trade the berths of two stays, for the boats that are in for the week.

    The same trade as a season, and the same refusal: two moves in a row cannot do it, because each
    boat would have to sit on the berth the other one still holds.
    """
    traded = swap_stays(
        context.connection,
        context.clock,
        first,
        second,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    lines = [
        f"{traded.first.vessel_name}: {traded.first.left_code} -> {traded.first.took_code}",
        f"{traded.second.vessel_name}: {traded.second.left_code} -> {traded.second.took_code}",
    ]
    if dry_run:
        lines.append("both boats are still where they were (dry run)")
    context.emit(
        {
            "first": _stay_payload(traded.first),
            "second": _stay_payload(traded.second),
            "tide_mm": traded.tide_mm,
            "dry_run": traded.dry_run,
        },
        "\n".join(lines),
    )


def _stay_payload(side: StaySide) -> dict[str, object]:
    return {
        "stay": side.stay.id,
        "vessel": side.stay.vessel_id,
        "vessel_name": side.vessel_name,
        "left_berth_code": side.left_code,
        "took_berth_code": side.took_code,
        "arrival": side.stay.period.start.isoformat(),
        "departure": side.stay.period.end.isoformat(),
    }
