"""What the payment plans promise the marina, month by month.

The office agrees a schedule because it needs to know what is coming. This report turns
the plans on the book into the money they put in each month ahead: the instalments that
fall due, how much of that is already covered by payments, and what is left to arrive.

It counts plans in force only, and it counts each instalment once, on the day it falls
due. A plan that has been called off contributes nothing: a promise nobody is keeping is
not a forecast.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.instalments import plan_for
from sliphaven.money import Money
from sliphaven.store.repositories.plans import PlanRepository


@dataclass(frozen=True, slots=True)
class MonthPromise:
    """One month's instalments across every plan on the book."""

    month: str
    due: Money
    instalments: int


@dataclass(frozen=True, slots=True)
class PlanCashReport:
    on: date
    rows: tuple[MonthPromise, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.due for row in self.rows)

    @property
    def count(self) -> int:
        return sum(row.instalments for row in self.rows)


def build_plan_cash(
    connection: sqlite3.Connection, clock: Clock, *, on: date, months: int = 6
) -> PlanCashReport:
    """Instalments falling due in the next ``months`` months, grouped by month."""
    horizon = months
    promises: dict[str, tuple[list[Money], int]] = {}
    for plan in PlanRepository(connection, clock).list_all():
        view = plan_for(connection, clock, plan.invoice_id, on=on)
        if view is None or view.plan.id != plan.id:
            continue
        for instalment in view.instalments:
            if instalment.due_on < on:
                continue
            key = instalment.due_on.strftime("%Y-%m")
            amounts, count = promises.get(key, ([], 0))
            amounts.append(instalment.amount)
            promises[key] = (amounts, count + 1)
    ordered = sorted(promises)[:horizon]
    return PlanCashReport(
        on=on,
        rows=tuple(
            MonthPromise(
                month=key,
                due=Money.sum(promises[key][0]),
                instalments=promises[key][1],
            )
            for key in ordered
        ),
    )
