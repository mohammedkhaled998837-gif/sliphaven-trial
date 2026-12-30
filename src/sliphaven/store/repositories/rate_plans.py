"""Tariffs: one plan per berth class, season and billing unit, dated."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import PowerTier, RatePlan
from sliphaven.spec.enums import BerthClass, RateUnit, Season
from sliphaven.store.repositories.common import (
    Audited,
    bound_list,
    insert_row,
    integer,
    opt_integer,
    require_actor,
    text,
)

_COLUMNS = (
    "id, code, berth_class, season, unit, amount_cents, min_nights, "
    "liveaboard_cents_per_night, water_cents_per_night, power_included_kwh_milli, "
    "water_cents_per_m3, "
    "effective_from"
)


def _to_plan(row: sqlite3.Row) -> RatePlan:
    return RatePlan(
        id=text(row, "id"),
        code=text(row, "code"),
        berth_class=BerthClass.parse(text(row, "berth_class")),
        season=Season.parse(text(row, "season")),
        unit=RateUnit.parse(text(row, "unit")),
        amount=Money(integer(row, "amount_cents")),
        min_nights=integer(row, "min_nights"),
        liveaboard_per_night=Money(integer(row, "liveaboard_cents_per_night")),
        water_per_night=Money(integer(row, "water_cents_per_night")),
        power_included_kwh_milli=integer(row, "power_included_kwh_milli"),
        water_cents_per_m3=integer(row, "water_cents_per_m3"),
        effective_from=date.fromisoformat(text(row, "effective_from")),
    )


class RatePlanRepository(Audited):
    def create(
        self,
        *,
        code: str,
        berth_class: BerthClass,
        season: Season,
        unit: RateUnit,
        amount: Money,
        effective_from: date,
        min_nights: int = 1,
        liveaboard_per_night: Money | None = None,
        water_per_night: Money | None = None,
        power_included_kwh_milli: int = 0,
        water_cents_per_m3: int = 0,
        tiers: list[tuple[int | None, int]] | None = None,
        actor: str,
    ) -> RatePlan:
        actor = require_actor(actor)
        clean_code = code.strip().upper()
        if not clean_code:
            raise ValidationError("a rate plan needs a code")
        if amount.is_negative:
            raise ValidationError("a rate cannot be negative", given=str(amount))
        if min_nights < 1:
            raise ValidationError("minimum nights must be at least one", given=min_nights)
        if power_included_kwh_milli < 0:
            raise ValidationError("included power cannot be negative")
        if self._row("SELECT 1 FROM rate_plans WHERE code = ?", (clean_code,)):
            raise ConflictError("a rate plan with that code already exists", code=clean_code)
        plan = RatePlan(
            id=new_id("rpl", now=self._clock.now()),
            code=clean_code,
            berth_class=berth_class,
            season=season,
            unit=unit,
            amount=amount,
            min_nights=min_nights,
            liveaboard_per_night=liveaboard_per_night or Money.zero(),
            water_per_night=water_per_night or Money.zero(),
            power_included_kwh_milli=power_included_kwh_milli,
            water_cents_per_m3=water_cents_per_m3,
            effective_from=effective_from,
        )
        insert_row(
            self._connection,
            "rate_plans",
            {
                "id": plan.id,
                "code": plan.code,
                "berth_class": plan.berth_class.value,
                "season": plan.season.value,
                "unit": plan.unit.value,
                "amount_cents": plan.amount.cents,
                "min_nights": plan.min_nights,
                "liveaboard_cents_per_night": plan.liveaboard_per_night.cents,
                "water_cents_per_night": plan.water_per_night.cents,
                "power_included_kwh_milli": plan.power_included_kwh_milli,
                "water_cents_per_m3": plan.water_cents_per_m3,
                "effective_from": plan.effective_from.isoformat(),
            },
        )
        for ordinal, (up_to, cents) in enumerate(tiers or [], start=1):
            self.add_tier(plan.id, ordinal=ordinal, up_to_kwh_milli=up_to, cents_per_kwh=cents)
        self.audit(
            "rate_plan.create",
            "rate_plan",
            plan.id,
            {"code": plan.code, "amount_cents": plan.amount.cents},
            actor=actor,
        )
        return plan

    def add_tier(
        self,
        plan_id: str,
        *,
        ordinal: int,
        up_to_kwh_milli: int | None,
        cents_per_kwh: int,
    ) -> PowerTier:
        if ordinal < 1:
            raise ValidationError("tier ordinals start at one", given=ordinal)
        if cents_per_kwh < 0:
            raise ValidationError("a power rate cannot be negative", given=cents_per_kwh)
        if up_to_kwh_milli is not None and up_to_kwh_milli <= 0:
            raise ValidationError("a tier boundary must be positive", given=up_to_kwh_milli)
        insert_row(
            self._connection,
            "power_tiers",
            {
                "plan_id": plan_id,
                "ordinal": ordinal,
                "up_to_kwh_milli": up_to_kwh_milli,
                "cents_per_kwh": cents_per_kwh,
            },
        )
        return PowerTier(
            plan_id=plan_id,
            ordinal=ordinal,
            up_to_kwh_milli=up_to_kwh_milli,
            cents_per_kwh=cents_per_kwh,
        )

    def get(self, plan_id: str) -> RatePlan:
        row = self._row(f"SELECT {_COLUMNS} FROM rate_plans WHERE id = ?", (plan_id,))
        if row is None:
            raise NotFoundError("no rate plan with that id", plan_id=plan_id)
        return _to_plan(row)

    def find_by_code(self, code: str) -> RatePlan | None:
        row = self._row(
            f"SELECT {_COLUMNS} FROM rate_plans WHERE code = ?", (code.strip().upper(),)
        )
        return None if row is None else _to_plan(row)

    def list_by_ids(self, plan_ids: list[str]) -> list[RatePlan]:
        if not plan_ids:
            return []
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM rate_plans WHERE id IN (SELECT value FROM json_each(?))",
            (bound_list(plan_ids),),
        )
        return [_to_plan(row) for row in rows]

    def list_all(self) -> list[RatePlan]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM rate_plans ORDER BY berth_class, season, effective_from"
        )
        return [_to_plan(row) for row in rows]

    def resolve(
        self,
        *,
        berth_class: BerthClass,
        season: Season,
        unit: RateUnit,
        on: date,
    ) -> RatePlan | None:
        """The plan in force on ``on``: the newest one that has started."""
        row = self._row(
            f"SELECT {_COLUMNS} FROM rate_plans "
            "WHERE berth_class = ? AND season = ? AND unit = ? AND effective_from <= ? "
            "ORDER BY effective_from DESC, code DESC LIMIT 1",
            (berth_class.value, season.value, unit.value, on.isoformat()),
        )
        return None if row is None else _to_plan(row)

    def tiers_for_many(self, plan_ids: list[str]) -> dict[str, list[PowerTier]]:
        """Every plan's tiers in one query, keyed by plan id."""
        if not plan_ids:
            return {}
        rows = self._rows(
            "SELECT plan_id, ordinal, up_to_kwh_milli, cents_per_kwh FROM power_tiers "
            "WHERE plan_id IN (SELECT value FROM json_each(?)) ORDER BY plan_id, ordinal",
            (bound_list(plan_ids),),
        )
        grouped: dict[str, list[PowerTier]] = {}
        for row in rows:
            grouped.setdefault(text(row, "plan_id"), []).append(
                PowerTier(
                    plan_id=text(row, "plan_id"),
                    ordinal=integer(row, "ordinal"),
                    up_to_kwh_milli=opt_integer(row, "up_to_kwh_milli"),
                    cents_per_kwh=integer(row, "cents_per_kwh"),
                )
            )
        return grouped

    def tiers_for(self, plan_id: str) -> list[PowerTier]:
        rows = self._rows(
            "SELECT plan_id, ordinal, up_to_kwh_milli, cents_per_kwh FROM power_tiers "
            "WHERE plan_id = ? ORDER BY ordinal",
            (plan_id,),
        )
        return [
            PowerTier(
                plan_id=text(row, "plan_id"),
                ordinal=integer(row, "ordinal"),
                up_to_kwh_milli=opt_integer(row, "up_to_kwh_milli"),
                cents_per_kwh=integer(row, "cents_per_kwh"),
            )
            for row in rows
        ]
