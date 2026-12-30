"""Text rendering: aligned tables and money, nothing else.

Renderers format only. Every number they show was computed in the domain, so a
reporting bug cannot hide in a formatter.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Protocol

from sliphaven.money import Money


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    if not headers:
        raise ValueError("a table needs headers")
    widths = [len(header) for header in headers]
    for row in rows:
        if len(row) != len(headers):
            raise ValueError("every row must have one cell per header")
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = [
        "  ".join(header.ljust(widths[index]) for index, header in enumerate(headers)).rstrip(),
        "  ".join("-" * width for width in widths),
    ]
    for row in rows:
        lines.append(
            "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        )
    return "\n".join(lines)


def listing(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    empty: str,
    *,
    footer: str | None = None,
) -> str:
    """A table, or the sentence that says why there is nothing to show.

    Every listing command answers the same way when a filter matched nothing:
    one plain sentence, never a header row with no body, so a script reading the
    output never mistakes an empty result for a broken one.
    """
    if not rows:
        return empty
    body = table(headers, rows)
    return body if footer is None else f"{body}\n{footer}"


def field_table(rows: Sequence[tuple[str, str]]) -> str:
    """A two-column screen: the field on the left, its value on the right."""
    return table(["field", "value"], [[name, value] for name, value in rows])


def money(amount: Money) -> str:
    return str(amount)


def percent(fraction: Decimal) -> str:
    return f"{float(fraction) * 100:.1f}%"


def yes_no(value: bool) -> str:
    return "yes" if value else "no"


class ReadingLike(Protocol):
    """What a meter reading and a water reading have in common."""

    @property
    def id(self) -> str: ...

    @property
    def berth_id(self) -> str: ...

    @property
    def contract_id(self) -> str | None: ...

    @property
    def stay_id(self) -> str | None: ...

    @property
    def read_on(self) -> date: ...


def reading_payload(reading: ReadingLike, *, quantity: str, amount: object) -> dict[str, object]:
    """The JSON body of one reading; the two kinds differ only in their quantity.

    A reading that was corrected carries what it said before and why, because the number on the row
    is only half the answer to a bill that looks wrong.
    """
    body: dict[str, object] = {
        "id": reading.id,
        "berth_id": reading.berth_id,
        "contract_id": reading.contract_id,
        "stay_id": reading.stay_id,
        "read_on": reading.read_on.isoformat(),
        quantity: amount,
    }
    corrected_on = getattr(reading, "corrected_on", None)
    if corrected_on is not None:
        body["corrected_on"] = corrected_on.isoformat()
        body["previous_" + quantity] = getattr(reading, "previous_" + quantity, None)
        body["correct_reason"] = getattr(reading, "correct_reason", "")
        body["corrected"] = True
    return body
