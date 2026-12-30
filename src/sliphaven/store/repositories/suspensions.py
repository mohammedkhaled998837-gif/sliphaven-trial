"""Contract suspensions: windows where the berth is held but not billed."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, RuleViolation, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import ContractSuspension
from sliphaven.store.repositories.common import Audited, require_actor, text
from sliphaven.store.repositories.contracts import ContractRepository

_COLUMNS = "id, contract_id, start_date, end_date, reason, created_at"


def _to_suspension(row: sqlite3.Row) -> ContractSuspension:
    return ContractSuspension(
        id=text(row, "id"),
        contract_id=text(row, "contract_id"),
        period=DateRange(
            date.fromisoformat(text(row, "start_date")),
            date.fromisoformat(text(row, "end_date")),
        ),
        reason=text(row, "reason"),
        created_at=text(row, "created_at"),
    )


class SuspensionRepository(Audited):
    def add(
        self,
        *,
        contract_id: str,
        period: DateRange,
        reason: str,
        actor: str,
    ) -> ContractSuspension:
        actor = require_actor(actor)
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("a suspension needs a reason")
        if period.days < 1:
            raise ValidationError("a suspension must cover at least one day", given=str(period))
        contract = ContractRepository(self._connection, self._clock).get(contract_id)
        if not period.overlaps(contract.period):
            # A suspension outside the season is a typo, not a decision: it moves
            # no billable day and reads as if the berth had been released.
            raise RuleViolation(
                "a suspension has to fall inside the contract's own period",
                contract=contract.id,
                suspension=str(period),
                contract_period=str(contract.period),
            )
        suspension = ContractSuspension(
            id=new_id("sus", now=self._clock.now()),
            contract_id=contract_id,
            period=period,
            reason=clean_reason,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            f"INSERT INTO contract_suspensions ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?)",
            (
                suspension.id,
                suspension.contract_id,
                suspension.period.start.isoformat(),
                suspension.period.end.isoformat(),
                suspension.reason,
                suspension.created_at,
            ),
        )
        self.audit(
            "contract.suspend",
            "contract",
            contract_id,
            {"period": str(period), "reason": clean_reason},
            actor=actor,
        )
        return suspension

    def get(self, suspension_id: str) -> ContractSuspension:
        row = self._row(
            f"SELECT {_COLUMNS} FROM contract_suspensions WHERE id = ?", (suspension_id,)
        )
        if row is None:
            raise NotFoundError("no suspension with that id", suspension_id=suspension_id)
        return _to_suspension(row)

    def list_for_contract(self, contract_id: str) -> list[ContractSuspension]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM contract_suspensions WHERE contract_id = ? "
            "ORDER BY start_date",
            (contract_id,),
        )
        return [_to_suspension(row) for row in rows]

    def suspended_days_by_contract(self, period: DateRange) -> dict[str, int]:
        """Suspended days inside ``period`` per contract, from one query.

        A suspension that overlaps the period edge only counts the days inside
        it, which is why the overlap is computed in SQL with julianday rather
        than by summing stored durations.
        """
        rows = self._rows(
            """
            SELECT s.contract_id,
                   sum(max(0, CAST(
                       julianday(min(s.end_date, c.end_date, coalesce(c.bill_until, c.end_date), ?))
                       - julianday(max(s.start_date, c.start_date, ?)) AS INTEGER
                   ))) AS days
              FROM contract_suspensions s JOIN contracts c ON c.id = s.contract_id
             WHERE s.end_date > ? AND s.start_date < ?
             GROUP BY s.contract_id
            """,
            (
                period.end.isoformat(),
                period.start.isoformat(),
                period.start.isoformat(),
                period.end.isoformat(),
            ),
        )
        return {text(row, "contract_id"): int(row["days"]) for row in rows}
