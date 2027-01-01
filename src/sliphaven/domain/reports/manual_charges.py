"""What the office put on bills by hand, and what it said it was for.

A charge that is not in the tariff is the one kind of revenue nobody can predict, so it is
also the kind that needs reading back: a broken cleat every week is a berth problem, and a
description that says "adjustment" tells the auditor nothing. The record is the audit trail
the charge already wrote, joined to the invoice so the report names the bill rather than an
identifier.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import text

#: The audit action a manual charge writes; a tariff line never produces one.
CHARGE_ACTION = "invoice.charge"


@dataclass(frozen=True, slots=True)
class ManualCharge:
    """One charge somebody typed onto an invoice, and the bill it landed on."""

    at: datetime
    invoice_number: str
    owner_name: str
    kind: str
    description: str
    amount: Money
    actor: str


@dataclass(frozen=True, slots=True)
class ChargeLog:
    period: DateRange
    rows: tuple[ManualCharge, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    @property
    def invoices(self) -> int:
        return len({row.invoice_number for row in self.rows})

    def by_kind(self) -> dict[str, Money]:
        """What each kind of charge came to, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.kind] = totals.get(row.kind, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda item: (-item[1].cents, item[0])))

    def by_actor(self) -> dict[str, int]:
        """How many charges each person put on a bill, busiest first."""
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[row.actor] = counts.get(row.actor, 0) + 1
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _detail(raw: str) -> dict[str, object]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValidationError("a charge record is not readable", given=raw[:40]) from error
    if not isinstance(parsed, dict):
        raise ValidationError("a charge record is not an object", given=raw[:40])
    return parsed


def _cents(detail: dict[str, object]) -> int:
    """The amount a charge record carries, or a refusal if it carries none."""
    amount = detail.get("amount_cents")
    if not isinstance(amount, int) or amount <= 0:
        raise ValidationError("a charge record has no amount", given=str(amount))
    return amount


def build_charge_log(connection: sqlite3.Connection, period: DateRange) -> ChargeLog:
    """Read the manual charges recorded inside a window, oldest first."""
    rows = movements(
        connection,
        """
        SELECT coalesce(json_extract(a.detail,'$.on'),a.at) AS at, a.actor, a.detail,
               i.number AS invoice_number, o.name AS owner_name
          FROM audit_events a
          JOIN invoices i ON i.id = a.entity_id
          CROSS JOIN boundaries
          LEFT JOIN owners o ON o.id = json_extract(i.terms,'$.owner')
         WHERE a.action = ?
           AND NOT coalesce(json_extract(a.detail,'$.metered'),
             json_extract(a.detail,'$.description') LIKE 'corrected meter reading of %'
             OR json_extract(a.detail,'$.description') LIKE 'corrected water reading of %',0)
           AND coalesce(json_extract(a.detail,'$.on'),a.at) >= first_day
           AND coalesce(json_extract(a.detail,'$.on'),a.at) < after_last
         ORDER BY at, a.rowid
        """,
        period,
        params=(CHARGE_ACTION,),
    )
    made: list[ManualCharge] = []
    for row in rows:
        detail = _detail(text(row, "detail"))
        made.append(
            ManualCharge(
                at=datetime.fromisoformat(text(row, "at")),
                invoice_number=text(row, "invoice_number"),
                owner_name=text(row, "owner_name") if row["owner_name"] else "unknown owner",
                kind=str(detail.get("kind", "adjustment")),
                description=str(detail.get("description", "")),
                amount=Money(_cents(detail)),
                actor=text(row, "actor"),
            )
        )
    return ChargeLog(period=period, rows=tuple(made))
