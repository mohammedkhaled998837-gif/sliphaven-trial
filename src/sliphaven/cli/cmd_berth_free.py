"""Which berths are free for a window, and which of those fit a boat.

This is the question the office answers on the phone, and it reads the same
occupancy and fit rules a booking does. It sits apart from the berth register
because it is a question about a period rather than a fact about a berth.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.availability_query import free_berths
from sliphaven.errors import NotFoundError
from sliphaven.lengths import format_metres, parse_metres
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Vessel
from sliphaven.spec.enums import BerthClass, VesselType


def register(root: click.Group) -> None:
    """Attach the availability question to the berth group."""
    group = root.commands.get("berth")
    if not isinstance(group, click.Group):
        raise RuntimeError("the berth group has to be registered before its availability command")
    group.add_command(free)


@click.command("free")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--class", "berth_class", type=click.Choice([c.value for c in BerthClass]))
@click.option("--loa", default=None, help="Vessel length overall, in metres.")
@click.option("--beam", default=None, help="Vessel beam, in metres.")
@click.option("--draft", default=None, help="Vessel draft, in metres.")
@click.option("--tide", default=0, show_default=True, type=int, help="Tide height in mm.")
@click.pass_obj
def free(
    context: AppContext,
    start: date,
    end: date,
    berth_class: str | None,
    loa: str | None,
    beam: str | None,
    draft: str | None,
    tide: int,
) -> None:
    """Berths with nothing booked over a window, and which of them fit a boat."""
    vessel = None
    if loa or beam or draft:
        if not (loa and beam):
            raise NotFoundError("a vessel needs at least a length and a beam")
        vessel = Vessel(
            id="quote",
            owner_id="quote",
            name="quoted boat",
            registration="QUOTE",
            loa_mm=parse_metres(loa),
            beam_mm=parse_metres(beam),
            draft_mm=parse_metres(draft or "0"),
            vessel_type=VesselType.SAIL,
            created_at="",
            updated_at="",
        )
    rows = free_berths(
        context.connection,
        context.clock,
        DateRange(start, end),
        context.fit_policy,
        berth_class=BerthClass.parse(berth_class) if berth_class else None,
        vessel=vessel,
        tide_mm=tide,
    )
    body = (
        table(
            ["berth", "class", "length", "beam", "depth", "fits"],
            [
                [
                    row.berth.code,
                    row.berth.berth_class.value,
                    format_metres(row.berth.length_mm),
                    format_metres(row.berth.beam_mm),
                    format_metres(row.berth.depth_mm),
                    "-" if row.fits is None else ("yes" if row.fits else row.reason),
                ]
                for row in rows
            ],
        )
        if rows
        else "nothing is free for that window"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "berths": [
                {
                    "berth": row.berth.code,
                    "class": row.berth.berth_class.value,
                    "length_mm": row.berth.length_mm,
                    "fits": row.fits,
                    "reason": row.reason,
                }
                for row in rows
            ],
            "free": len(rows),
            "fitting": sum(1 for row in rows if row.fits),
        },
        body,
    )
