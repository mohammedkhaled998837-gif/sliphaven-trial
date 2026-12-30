"""Transient stays: short occupancy with a nightly tariff."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Stay
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    flag,
    insert_row,
    now_iso,
    opt_text,
    require_actor,
    require_vessel_of_owner,
    select_by_ids,
    text,
    update_row,
)
from sliphaven.store.repositories.rate_plans import RatePlanRepository

_COLUMNS = (
    "id, owner_id, vessel_id, berth_id, arrival_date, departure_date, rate_plan_id, "
    "liveaboard, status, checked_out_on, created_at, updated_at"
)


def _to_stay(row: sqlite3.Row) -> Stay:
    return Stay(
        id=text(row, "id"),
        owner_id=text(row, "owner_id"),
        vessel_id=text(row, "vessel_id"),
        berth_id=text(row, "berth_id"),
        period=DateRange(
            date.fromisoformat(text(row, "arrival_date")),
            date.fromisoformat(text(row, "departure_date")),
        ),
        rate_plan_id=text(row, "rate_plan_id"),
        liveaboard=flag(row, "liveaboard"),
        status=StayStatus.parse(text(row, "status")),
        checked_out_on=(
            None
            if opt_text(row, "checked_out_on") is None
            else date.fromisoformat(opt_text(row, "checked_out_on") or "")
        ),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


class StayRepository(Audited):
    def create(
        self,
        *,
        owner_id: str,
        vessel_id: str,
        berth_id: str,
        period: DateRange,
        rate_plan_id: str,
        liveaboard: bool,
        actor: str,
    ) -> Stay:
        actor = require_actor(actor)
        if period.nights < 1:
            raise ValidationError("a stay needs at least one night", given=str(period))
        require_vessel_of_owner(self._connection, self._clock, owner_id, vessel_id)
        # A booking names a berth and a tariff by id; a mistyped one used to reach
        # the database and come back as a foreign-key failure with no explanation.
        BerthRepository(self._connection, self._clock).get(berth_id)
        RatePlanRepository(self._connection, self._clock).get(rate_plan_id)
        stamp = now_iso(self._clock)
        stay = Stay(
            id=new_id("sty", now=self._clock.now()),
            owner_id=owner_id,
            vessel_id=vessel_id,
            berth_id=berth_id,
            period=period,
            rate_plan_id=rate_plan_id,
            liveaboard=liveaboard,
            status=StayStatus.PLANNED,
            checked_out_on=None,
            created_at=stamp,
            updated_at=stamp,
        )
        insert_row(
            self._connection,
            "stays",
            {
                "id": stay.id,
                "owner_id": stay.owner_id,
                "vessel_id": stay.vessel_id,
                "berth_id": stay.berth_id,
                "arrival_date": stay.period.start.isoformat(),
                "departure_date": stay.period.end.isoformat(),
                "rate_plan_id": stay.rate_plan_id,
                "liveaboard": 1 if stay.liveaboard else 0,
                "status": stay.status.value,
                "checked_out_on": None,
                "created_at": stay.created_at,
                "updated_at": stay.updated_at,
            },
        )
        self.audit(
            "stay.create",
            "stay",
            stay.id,
            {
                "berth_id": berth_id,
                "vessel_id": vessel_id,
                "period": str(period),
                "liveaboard": liveaboard,
            },
            actor=actor,
        )
        return stay

    def get(self, stay_id: str) -> Stay:
        row = self._row(f"SELECT {_COLUMNS} FROM stays WHERE id = ?", (stay_id,))
        if row is None:
            raise NotFoundError("no stay with that id", stay_id=stay_id)
        return _to_stay(row)

    def list_all(
        self,
        *,
        status: StayStatus | None = None,
        berth_id: str | None = None,
        vessel_id: str | None = None,
        owner_id: str | None = None,
    ) -> list[Stay]:
        where = (
            Where()
            .equals("status", status.value if status else None)
            .equals("berth_id", berth_id)
            .equals("vessel_id", vessel_id)
            .equals("owner_id", owner_id)
        )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM stays{where.clause()} ORDER BY arrival_date, id",
            where.params,
        )
        return [_to_stay(row) for row in rows]

    def list_by_ids(self, stay_ids: list[str]) -> list[Stay]:
        return select_by_ids(
            self, "stays", _COLUMNS, stay_ids, order_by="arrival_date, id", mapper=_to_stay
        )

    def _change(
        self,
        action: str,
        stay: Stay,
        values: dict[str, object],
        detail: dict[str, object],
        *,
        actor: str,
    ) -> Stay:
        """Write the fields, record what changed, and hand back the stay as it stands."""
        update_row(
            self._connection,
            "stays",
            key={"id": stay.id},
            values={**values, "updated_at": now_iso(self._clock)},
        )
        self.audit(action, "stay", stay.id, detail, actor=actor)
        return self.get(stay.id)

    def set_status(self, stay_id: str, status: StayStatus, *, actor: str) -> Stay:
        actor = require_actor(actor)
        stay = self.get(stay_id)
        if stay.status is status:
            return stay
        return self._change(
            "stay.status",
            stay,
            {"status": status.value},
            {"from": stay.status.value, "to": status.value},
            actor=actor,
        )

    def set_departure(self, stay_id: str, departure: date, *, actor: str) -> Stay:
        actor = require_actor(actor)
        stay = self.get(stay_id)
        if departure <= stay.period.start:
            raise ValidationError(
                "a stay must depart after it arrives", given=departure.isoformat()
            )
        if departure == stay.period.end:
            return stay
        return self._change(
            "stay.departure",
            stay,
            {"departure_date": departure.isoformat()},
            {"from": stay.period.end.isoformat(), "to": departure.isoformat()},
            actor=actor,
        )

    def check_out(self, stay_id: str, on: date, *, actor: str) -> Stay:
        """Record the day the boat actually left; the booking end stays as booked."""
        actor = require_actor(actor)
        stay = self.get(stay_id)
        if stay.status is StayStatus.CHECKED_OUT:
            return stay
        if on < stay.period.start:
            raise ValidationError(
                "a stay cannot be checked out before it arrives", given=on.isoformat()
            )
        return self._change(
            "stay.checkout",
            stay,
            {"status": StayStatus.CHECKED_OUT.value, "checked_out_on": on.isoformat()},
            {"on": on.isoformat(), "booked_departure": stay.period.end.isoformat()},
            actor=actor,
        )

    def set_berth(self, stay_id: str, berth_id: str, *, actor: str) -> Stay:
        """Move a stay to another berth; the caller has already proved it fits."""
        actor = require_actor(actor)
        stay = self.get(stay_id)
        if stay.berth_id == berth_id:
            return stay
        return self._change(
            "stay.move",
            stay,
            {"berth_id": berth_id},
            {"from": stay.berth_id, "to": berth_id},
            actor=actor,
        )
