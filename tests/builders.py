"""Entity builders for the rules that need no database.

The domain takes records and returns values, so its tests construct records
directly. Defaults here are one realistic medium berth and one 11.5 m sailboat,
and each test overrides only the field it is about.
"""

from __future__ import annotations

from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import (
    Berth,
    Contract,
    PowerTier,
    RatePlan,
    Stay,
    Vessel,
)
from sliphaven.spec.enums import (
    BerthClass,
    BerthStatus,
    ContractStatus,
    RateUnit,
    Season,
    StayStatus,
    VesselType,
)

STAMP = "2026-05-01T08:00:00+00:00"


def berth(
    *,
    id: str = "brt_1",
    code: str = "A1",
    dock_id: str = "dck_1",
    berth_class: BerthClass = BerthClass.MEDIUM,
    length_mm: int = 12000,
    beam_mm: int = 4200,
    depth_mm: int = 2500,
    power_amps: int = 32,
    has_water: bool = True,
    status: BerthStatus = BerthStatus.IN_SERVICE,
) -> Berth:
    return Berth(
        id=id,
        dock_id=dock_id,
        code=code,
        berth_class=berth_class,
        length_mm=length_mm,
        beam_mm=beam_mm,
        depth_mm=depth_mm,
        power_amps=power_amps,
        has_water=has_water,
        status=status,
    )


def vessel(
    *,
    id: str = "ves_1",
    name: str = "Sea Otter",
    loa_mm: int = 11500,
    beam_mm: int = 3600,
    draft_mm: int = 1800,
    vessel_type: VesselType = VesselType.SAIL,
) -> Vessel:
    return Vessel(
        id=id,
        owner_id="own_1",
        name=name,
        registration="US-1234",
        loa_mm=loa_mm,
        beam_mm=beam_mm,
        draft_mm=draft_mm,
        vessel_type=vessel_type,
        created_at=STAMP,
        updated_at=STAMP,
    )


def plan(
    *,
    id: str = "rpl_1",
    code: str = "MED-SUMMER",
    berth_class: BerthClass = BerthClass.MEDIUM,
    season: Season = Season.SUMMER,
    unit: RateUnit = RateUnit.NIGHT,
    amount: str = "75.00",
    min_nights: int = 1,
    liveaboard: str = "10.00",
    water: str = "3.00",
    included_kwh_milli: int = 0,
) -> RatePlan:
    return RatePlan(
        id=id,
        code=code,
        berth_class=berth_class,
        season=season,
        unit=unit,
        amount=Money.parse(amount),
        min_nights=min_nights,
        liveaboard_per_night=Money.parse(liveaboard),
        water_per_night=Money.parse(water),
        power_included_kwh_milli=included_kwh_milli,
        effective_from=date(2026, 1, 1),
    )


def tiers(*spec: tuple[int | None, int]) -> list[PowerTier]:
    return [
        PowerTier(plan_id="rpl_1", ordinal=index, up_to_kwh_milli=up_to, cents_per_kwh=cents)
        for index, (up_to, cents) in enumerate(spec, start=1)
    ]


def contract(
    *,
    id: str = "ctr_1",
    period: DateRange | None = None,
    season: Season = Season.SUMMER,
    status: ContractStatus = ContractStatus.ACTIVE,
    deposit: str = "0.00",
) -> Contract:
    return Contract(
        id=id,
        owner_id="own_1",
        vessel_id="ves_1",
        berth_id="brt_1",
        season=season,
        period=period or DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        rate_plan_id="rpl_1",
        status=status,
        deposit=Money.parse(deposit),
        created_at=STAMP,
        updated_at=STAMP,
    )


def stay(
    *,
    id: str = "sty_1",
    period: DateRange | None = None,
    liveaboard: bool = False,
    status: StayStatus = StayStatus.CHECKED_IN,
    checked_out_on: date | None = None,
) -> Stay:
    return Stay(
        id=id,
        owner_id="own_1",
        vessel_id="ves_1",
        berth_id="brt_1",
        period=period or DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        rate_plan_id="rpl_1",
        liveaboard=liveaboard,
        status=status,
        checked_out_on=checked_out_on,
        created_at=STAMP,
        updated_at=STAMP,
    )
