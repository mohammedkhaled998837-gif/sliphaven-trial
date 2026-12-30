"""What the meters say between one reading and the next.

A reading on its own is a number on a meter. The office bills the difference, and a
list that shows only the numbers makes the reader do the subtraction in their head
and get it wrong at the edge of a month. The same rule is applied to power and to
water, so the two lists read alike.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class Reading(Protocol):
    """Anything with a day and an amount on it, which is all a difference needs."""

    read_on: object

    def quantity(self) -> int:  # pragma: no cover - protocol shape only
        ...


@dataclass(frozen=True, slots=True)
class Usage:
    """One reading and what it added since the one before it."""

    position: int
    used: int | None
    """None for the first reading of an agreement: there is nothing to subtract."""


def usage_between(amounts: Sequence[int]) -> tuple[Usage, ...]:
    """The difference each reading added, in the order the readings were given.

    The first reading has no predecessor, so it reports no usage rather than
    pretending the whole meter was used in one day.
    """
    found: list[Usage] = []
    for index, amount in enumerate(amounts):
        used = None if index == 0 else amount - amounts[index - 1]
        found.append(Usage(position=index, used=used))
    return tuple(found)


def total_used(amounts: Sequence[int]) -> int:
    """The usage across a whole run of readings: last minus first, never below zero."""
    if len(amounts) < 2:
        return 0
    return max(0, amounts[-1] - amounts[0])
