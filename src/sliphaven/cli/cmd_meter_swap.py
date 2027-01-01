"""The day a berth changed meter, so the month's power is not read as a spike and a refund."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.meter_swap import MeterChange, swap_meter
from sliphaven.domain.meter_swap_report import build_meter_swap_report
from sliphaven.spec.entities import MeterSwap
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.meter_swaps import MeterSwapRepository


def register(root: click.Group) -> None:
    """Attach the meter change commands to the meter group the other module created."""
    group = root.commands.get("meter")
    if not isinstance(group, click.Group):
        raise RuntimeError("the meter group has to be registered before its swaps")
    group.add_command(swap)
    group.add_command(swaps)
    reports = root.commands.get("report")
    if not isinstance(reports, click.Group):
        raise RuntimeError("the report group has to be registered before the meter changes")
    reports.add_command(meter_swaps)
    export.add_command(meter_swaps_export)


def _payload(swap: MeterSwap) -> dict[str, object]:
    return {
        "id": swap.id,
        "berth": swap.berth_id,
        "on": swap.swapped_on.isoformat(),
        "old_serial": swap.old_serial,
        "new_serial": swap.new_serial,
        "closing_kwh": swap.closing_kwh_milli // 1000,
        "opening_kwh": swap.opening_kwh_milli // 1000,
        "reason": swap.reason or None,
    }


@click.command("swap")
@click.argument("berth")
@click.option("--on", "swapped_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--old-serial", required=True, help="The serial on the meter coming off.")
@click.option("--new-serial", required=True, help="The serial on the meter going on.")
@click.option("--closing", required=True, type=int, help="Final dial on the old meter, kWh.")
@click.option("--opening", default=0, show_default=True, type=int, help="What the new meter reads.")
@click.option("--reason", default="", help="Why the meter changed, in a line.")
@click.pass_obj
def swap(
    context: AppContext,
    berth: str,
    swapped_on: date | None,
    old_serial: str,
    new_serial: str,
    closing: int,
    opening: int,
    reason: str,
) -> None:
    """Change the meter on a berth and close the old one's reading.

    The closing reading is written against whatever contract or stay is on the berth that day, so
    the month's power is the old meter's last figure plus the new meter's first, rather than one
    number that looks like a fault.
    """
    change = swap_meter(
        context.connection,
        context.clock,
        resolve.berth(context.connection, context.clock, berth).id,
        on=swapped_on or context.clock.today(),
        old_serial=old_serial,
        new_serial=new_serial,
        closing_kwh=closing,
        opening_kwh=opening,
        reason=reason,
        actor=context.require_actor(),
    )
    lines = [
        f"berth {berth}: {change.swap.old_serial} -> {change.swap.new_serial}"
        f" on {change.swap.swapped_on}",
        f"old meter closed at {change.closing} kWh",
    ]
    if change.reading is not None:
        lines.append(f"that reading is on {change.billed_to}, so the month adds up")
    else:
        lines.append("nothing is signed on that berth, so the reading is only on the swap")
    from sliphaven.domain.dials import neighbours

    payload = _change_payload(change)
    prior, _ = neighbours(context.connection, "meter", change.swap.berth_id, change.swap.swapped_on)
    if prior is None:
        payload["note"] = "No earlier dial, counting from zero."
        lines.append(str(payload["note"]))
    context.emit(payload, "\n".join(lines))


@click.command("swaps")
@click.argument("berth")
@click.pass_obj
def swaps(context: AppContext, berth: str) -> None:
    """Every meter change on one berth, oldest first."""
    found = MeterSwapRepository(context.connection, context.clock).for_berth(
        resolve.berth(context.connection, context.clock, berth).id
    )
    body = (
        table(
            ["on", "old serial", "new serial", "closed at", "reason"],
            [
                [
                    swap.swapped_on.isoformat(),
                    swap.old_serial,
                    swap.new_serial,
                    f"{swap.closing_kwh_milli // 1000} kWh",
                    swap.reason or "-",
                ]
                for swap in found
            ],
        )
        if found
        else "that berth has never changed meter"
    )
    context.emit({"berth": berth, "swaps": [_payload(swap) for swap in found]}, body)


def _change_payload(change: MeterChange) -> dict[str, object]:
    payload = _payload(change.swap)
    payload.update(
        {
            "reading": None if change.reading is None else change.reading.id,
            "billed_to": change.billed_to,
        }
    )
    return payload


@click.command("meter-swaps")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--berth", "berth_ref", default=None, help="Only one berth.")
@click.pass_obj
def meter_swaps(context: AppContext, start: date, end: date, berth_ref: str | None) -> None:
    """Every meter change in a window, with both serials and the reading on each side."""
    berth_id = (
        None
        if berth_ref is None
        else resolve.berth(context.connection, context.clock, berth_ref).id
    )
    found = build_meter_swap_report(
        context.connection, context.clock, start=start, end=end, berth_id=berth_id
    )
    body = (
        table(
            ["on", "berth", "old serial", "new serial", "closed at"],
            [
                [
                    row.swap.swapped_on.isoformat(),
                    row.berth_code,
                    row.swap.old_serial,
                    row.swap.new_serial,
                    f"{row.closing_kwh} kWh",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} change(s) on {found.berths} berth(s), {found.closed_kwh} kWh closed"
        if found.rows
        else f"no meter changed between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "berths": found.berths,
            "closed_kwh": found.closed_kwh,
            "swaps": [{**_payload(row.swap), "berth_code": row.berth_code} for row in found.rows],
        },
        body,
    )


@export.command("meter-swaps")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def meter_swaps_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the meter changes in a window to a sheet the office can hand over."""
    found = build_meter_swap_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.swap.swapped_on.isoformat(),
            row.berth_code,
            row.swap.old_serial,
            row.swap.new_serial,
            str(row.closing_kwh),
            str(row.opening_kwh),
            row.swap.reason,
            row.swap.id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        ["on", "berth", "old_serial", "new_serial", "closed_kwh", "opened_kwh", "reason", "id"],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "changes": len(rows),
            "closed_kwh": found.closed_kwh,
        },
        f"{len(rows)} meter change(s) written to {path}; {found.closed_kwh} kWh closed",
    )
