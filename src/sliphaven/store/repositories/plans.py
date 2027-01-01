"""Payment plans: the schedule agreed with an owner, and the days it falls on."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import Instalment, PaymentPlan
from sliphaven.store.repositories.common import (
    Audited,
    insert_row,
    integer,
    opt_text,
    text,
    update_row,
)

_PLAN_COLUMNS = (
    "id, invoice_id, instalments, every_days, reason, agreed_on, created_at, "
    "cancelled_on, cancel_reason"
)
_INSTALMENT_COLUMNS = "id, plan_id, ordinal, due_on, amount_cents"


def _to_plan(row: sqlite3.Row) -> PaymentPlan:
    return PaymentPlan(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        instalments=integer(row, "instalments"),
        every_days=integer(row, "every_days"),
        reason=text(row, "reason"),
        agreed_on=date.fromisoformat(text(row, "agreed_on")),
        created_at=text(row, "created_at"),
        cancelled_on=None
        if opt_text(row, "cancelled_on") is None
        else date.fromisoformat(opt_text(row, "cancelled_on") or ""),
        cancel_reason=opt_text(row, "cancel_reason") or "",
    )


def _to_instalment(row: sqlite3.Row) -> Instalment:
    return Instalment(
        id=text(row, "id"),
        plan_id=text(row, "plan_id"),
        ordinal=integer(row, "ordinal"),
        due_on=date.fromisoformat(text(row, "due_on")),
        amount=Money(integer(row, "amount_cents")),
    )


class PlanRepository(Audited):
    def create(
        self,
        *,
        invoice_id: str,
        instalments: int,
        every_days: int,
        reason: str,
        agreed_on: date,
        amounts: tuple[Money, ...],
        actor: str,
    ) -> PaymentPlan:
        """Write the plan and its days in one go; the caller has checked both."""
        plan_id = new_id("pln", now=self._clock.now())
        now = self._clock.now().isoformat()
        self._connection.execute(
            "INSERT INTO payment_plans (id, invoice_id, instalments, every_days, reason,"
            " agreed_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                plan_id,
                invoice_id,
                instalments,
                every_days,
                reason,
                agreed_on.isoformat(),
                now,
            ),
        )
        for ordinal, amount in enumerate(amounts, start=1):
            insert_row(
                self._connection,
                "plan_instalments",
                {
                    "id": new_id("ins", now=self._clock.now()),
                    "plan_id": plan_id,
                    "ordinal": ordinal,
                    "due_on": date.fromordinal(
                        agreed_on.toordinal() + every_days * ordinal
                    ).isoformat(),
                    "amount_cents": amount.cents,
                },
            )
        self.audit(
            "invoice.plan",
            "invoice",
            invoice_id,
            {"instalments": instalments, "every_days": every_days, "reason": reason},
            actor=actor,
        )
        return self.get(plan_id)

    def get(self, plan_id: str) -> PaymentPlan:
        row = self._row(f"SELECT {_PLAN_COLUMNS} FROM payment_plans WHERE id = ?", (plan_id,))
        if row is None:
            raise KeyError(plan_id)
        return _to_plan(row)

    def for_invoice(self, invoice_id: str, *, on: date | None = None) -> PaymentPlan | None:
        """The plan in force on an invoice; a cancelled one is history, not a plan."""
        if on is not None:
            row = self._row(
                f"SELECT {_PLAN_COLUMNS} FROM payment_plans "
                "WHERE invoice_id=? AND agreed_on<=? "
                "AND (cancelled_on IS NULL OR cancelled_on>?)",
                (invoice_id, on.isoformat(), on.isoformat()),
            )
            return None if row is None else _to_plan(row)
        row = self._row(
            f"SELECT {_PLAN_COLUMNS} FROM payment_plans"
            " WHERE invoice_id = ? AND cancelled_on IS NULL",
            (invoice_id,),
        )
        return None if row is None else _to_plan(row)

    def cancel(self, plan_id: str, *, reason: str, on: date, actor: str) -> PaymentPlan:
        """Call the arrangement off, keeping the schedule and the reason on file."""
        plan = self.get(plan_id)
        update_row(
            self._connection,
            "payment_plans",
            key={"id": plan_id},
            values={"cancelled_on": on.isoformat(), "cancel_reason": reason},
        )
        self.audit(
            "invoice.plan_cancelled",
            "invoice",
            plan.invoice_id,
            {"reason": reason, "on": on.isoformat()},
            actor=actor,
        )
        return self.get(plan_id)

    def list_all(self) -> tuple[PaymentPlan, ...]:
        """Every plan on the book, oldest agreement first."""
        rows = self._rows(f"SELECT {_PLAN_COLUMNS} FROM payment_plans ORDER BY agreed_on, id", ())
        return tuple(_to_plan(row) for row in rows)

    def instalments(self, plan_id: str) -> tuple[Instalment, ...]:
        rows = self._rows(
            f"SELECT {_INSTALMENT_COLUMNS} FROM plan_instalments WHERE plan_id = ?"
            " ORDER BY ordinal",
            (plan_id,),
        )
        return tuple(_to_instalment(row) for row in rows)
