"""Seasonal contracts: the long-stay occupancy records and their money terms."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract
from sliphaven.spec.enums import ContractStatus, Season
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    insert_row,
    integer,
    now_iso,
    opt_text,
    require_actor,
    select_by_ids,
    text,
    update_row,
)

_COLUMNS = (
    "id, owner_id, vessel_id, berth_id, season, start_date, end_date, rate_plan_id, "
    "status, deposit_cents, created_at, updated_at"
)


def _to_contract(row: sqlite3.Row) -> Contract:
    return Contract(
        id=text(row, "id"),
        owner_id=text(row, "owner_id"),
        vessel_id=text(row, "vessel_id"),
        berth_id=text(row, "berth_id"),
        season=Season.parse(text(row, "season")),
        period=DateRange(
            date.fromisoformat(text(row, "start_date")),
            date.fromisoformat(text(row, "end_date")),
        ),
        rate_plan_id=text(row, "rate_plan_id"),
        status=ContractStatus.parse(text(row, "status")),
        deposit=Money(integer(row, "deposit_cents")),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


class ContractRepository(Audited):
    def create(
        self,
        *,
        owner_id: str,
        vessel_id: str,
        berth_id: str,
        season: Season,
        period: DateRange,
        rate_plan_id: str,
        deposit: Money,
        actor: str,
    ) -> Contract:
        actor = require_actor(actor)
        if period.days < 1:
            raise ValidationError("a contract must cover at least one day", given=str(period))
        if deposit.is_negative:
            raise ValidationError("a deposit cannot be negative", given=str(deposit))
        stamp = now_iso(self._clock)
        contract = Contract(
            id=new_id("ctr", now=self._clock.now()),
            owner_id=owner_id,
            vessel_id=vessel_id,
            berth_id=berth_id,
            season=season,
            period=period,
            rate_plan_id=rate_plan_id,
            status=ContractStatus.DRAFT,
            deposit=deposit,
            created_at=stamp,
            updated_at=stamp,
        )
        insert_row(
            self._connection,
            "contracts",
            {
                "id": contract.id,
                "owner_id": contract.owner_id,
                "vessel_id": contract.vessel_id,
                "berth_id": contract.berth_id,
                "season": contract.season.value,
                "start_date": contract.period.start.isoformat(),
                "end_date": contract.period.end.isoformat(),
                "rate_plan_id": contract.rate_plan_id,
                "status": contract.status.value,
                "deposit_cents": contract.deposit.cents,
                "created_at": contract.created_at,
                "updated_at": contract.updated_at,
            },
        )
        self.audit(
            "contract.create",
            "contract",
            contract.id,
            {
                "berth_id": berth_id,
                "vessel_id": vessel_id,
                "period": str(period),
                "deposit_cents": deposit.cents,
            },
            actor=actor,
        )
        return contract

    def get(self, contract_id: str) -> Contract:
        row = self._row(f"SELECT {_COLUMNS} FROM contracts WHERE id = ?", (contract_id,))
        if row is None:
            raise NotFoundError("no contract with that id", contract_id=contract_id)
        return _to_contract(row)

    def list_all(
        self,
        *,
        status: ContractStatus | None = None,
        berth_id: str | None = None,
        owner_id: str | None = None,
        vessel_id: str | None = None,
    ) -> list[Contract]:
        where = (
            Where()
            .equals("status", status.value if status else None)
            .equals("berth_id", berth_id)
            .equals("owner_id", owner_id)
            .equals("vessel_id", vessel_id)
        )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM contracts{where.clause()} ORDER BY start_date, id",
            where.params,
        )
        return [_to_contract(row) for row in rows]

    def for_billing(self, period: DateRange) -> list[Contract]:
        """Include the used portion of terminated seasons, preserving the agreed term."""
        rows = self._rows(
            f"SELECT {_COLUMNS}, bill_until FROM contracts "
            "WHERE start_date < ? AND end_date > ? AND "
            "(status IN ('active', 'suspended') OR (status = 'terminated' AND bill_until > ?)) "
            "ORDER BY start_date, id",
            (period.end.isoformat(), period.start.isoformat(), period.start.isoformat()),
        )
        due = []
        for row in rows:
            contract = _to_contract(row)
            until = opt_text(row, "bill_until")
            if until is not None:
                end = min(contract.period.end, date.fromisoformat(until))
                if end <= contract.period.start:
                    continue
                contract = replace(contract, period=DateRange(contract.period.start, end))
            due.append(contract)
        return due

    def list_by_ids(self, contract_ids: list[str]) -> list[Contract]:
        return select_by_ids(
            self,
            "contracts",
            _COLUMNS,
            contract_ids,
            order_by="start_date, id",
            mapper=_to_contract,
        )

    def set_status(
        self,
        contract_id: str,
        status: ContractStatus,
        *,
        actor: str,
        bill_until: date | None = None,
    ) -> Contract:
        actor = require_actor(actor)
        contract = self.get(contract_id)
        if contract.status is status:
            return contract
        update_row(
            self._connection,
            "contracts",
            key={"id": contract_id},
            values={
                "status": status.value,
                "updated_at": now_iso(self._clock),
                "bill_until": bill_until.isoformat() if bill_until else None,
            },
        )
        self.audit(
            "contract.status",
            "contract",
            contract_id,
            {"from": contract.status.value, "to": status.value},
            actor=actor,
        )
        return self.get(contract_id)

    def extend(self, contract_id: str, end: date, *, actor: str) -> Contract:
        actor = require_actor(actor)
        contract = self.get(contract_id)
        if end <= contract.period.start:
            raise ValidationError("a contract must end after it starts", given=end.isoformat())
        if end == contract.period.end:
            return contract
        update_row(
            self._connection,
            "contracts",
            key={"id": contract_id},
            values={"end_date": end.isoformat(), "updated_at": now_iso(self._clock)},
        )
        self.audit(
            "contract.extend",
            "contract",
            contract_id,
            {"from": contract.period.end.isoformat(), "to": end.isoformat()},
            actor=actor,
        )
        return self.get(contract_id)

    def reassign_owner(self, contract_id: str, owner_id: str, *, actor: str) -> Contract:
        """Hand a contract to another owner; the caller has checked it may move."""
        actor = require_actor(actor)
        contract = self.get(contract_id)
        if contract.owner_id == owner_id:
            return contract
        update_row(
            self._connection,
            "contracts",
            key={"id": contract_id},
            values={"owner_id": owner_id, "updated_at": now_iso(self._clock)},
        )
        self.audit(
            "contract.transfer",
            "contract",
            contract_id,
            {"from": contract.owner_id, "to": owner_id},
            actor=actor,
        )
        return self.get(contract_id)

    def set_berth(self, contract_id: str, berth_id: str, *, actor: str) -> Contract:
        """Move a contract to another berth; the caller has already proved it fits."""
        actor = require_actor(actor)
        contract = self.get(contract_id)
        if contract.berth_id == berth_id:
            return contract
        update_row(
            self._connection,
            "contracts",
            key={"id": contract_id},
            values={"berth_id": berth_id, "updated_at": now_iso(self._clock)},
        )
        self.audit(
            "contract.move",
            "contract",
            contract_id,
            {"from": contract.berth_id, "to": berth_id},
            actor=actor,
        )
        return self.get(contract_id)
