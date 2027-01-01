"""Rendering a run of readings: the same table for power and for water.

Both lists answer the same question, and they answer it on the same morning, so
they are rendered by one function. A change to how usage is shown cannot then land
in one list and miss the other.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from sliphaven.cli.kit import table
from sliphaven.domain.dials import intervals


def usage_table(
    rows: Sequence[tuple[str, str, int, str]],
    *,
    connection: sqlite3.Connection,
    utility: str,
    unit: str,
    scale: int,
    empty: str,
) -> tuple[str, list[int | None], int]:
    """The table for one run of readings, the usage per row, and the total.

    ``rows`` is one ``(id, read on, amount, note)`` per reading in the order the
    repository returned them, which is oldest first. ``scale`` turns the stored
    amount into the unit the list prints: 1000 for kilowatt hours held in
    thousandths, 1 for litres. ``note`` is the correction a reading carries, so a
    figure somebody changed is not read as the figure the meter showed.
    """
    if not rows:
        return empty, [], 0
    dial = intervals(connection, utility, [row[0] for row in rows])
    usage: list[int | None] = [
        dial[key]["used"] if dial[key]["previous"] is not None else None for key, *_ in rows
    ]
    body = table(
        ["id", "read on", unit, "used since", "note"],
        [
            [
                reading_id,
                read_on,
                _shown(amount, scale),
                _shown(dial[reading_id]["used"], scale),
                note if usage[index] is not None else "Counting from zero. " + note,
            ]
            for index, (reading_id, read_on, amount, note) in enumerate(rows)
        ],
    )
    return body, usage, sum(value or 0 for value in usage)


def correction_note(reading: object) -> str:
    """What the list says beside a reading somebody corrected, or nothing.

    A corrected figure is not the figure the meter showed, so the row says so, when it changed, what
    it said before and, when the correction reached a bill, what the bill moved by.
    """
    corrected_on = getattr(reading, "corrected_on", None)
    if corrected_on is None:
        return ""
    previous = getattr(reading, "previous_kwh_milli", None)
    if previous is None:
        previous = getattr(reading, "previous_litres", None)
    note = f"corrected {corrected_on.isoformat()}, was {previous or 0}"
    rebilled = getattr(reading, "rebill_cents", 0)
    if rebilled:
        from sliphaven.money import Money

        note += f", bill moved by {Money(rebilled)}"
    return note


def _shown(amount: int | None, scale: int) -> str:
    """One figure in the unit the list prints, or a dash when there is none."""
    if amount is None:
        return "-"
    return f"{amount / scale:.3f}" if scale > 1 else str(amount)


def history_lines(events: Sequence[object]) -> str:
    """The trail behind one reading as a table, or a line saying there is none."""
    if not events:
        return "nothing was written about that reading"
    return table(
        ["when", "who", "what", "detail"],
        [
            [
                str(getattr(event, "at", "")),
                str(getattr(event, "actor", "")),
                str(getattr(event, "action", "")),
                str(getattr(event, "detail", "")),
            ]
            for event in events
        ],
    )
