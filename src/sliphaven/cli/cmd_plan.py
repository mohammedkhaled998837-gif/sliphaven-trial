"""Rate plans: the tariffs every invoice is priced from."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, table
from sliphaven.domain.pricing.revision import revise_plan
from sliphaven.money import Money
from sliphaven.spec.entities import RatePlan
from sliphaven.spec.enums import BerthClass, RateUnit, Season
from sliphaven.store.repositories.rate_plans import RatePlanRepository


@click.group()
def plan() -> None:
    """Add and list rate plans."""


def register(root: click.Group) -> None:
    root.add_command(plan)


def _parse_tier(text: str) -> tuple[int | None, int]:
    """Parse ``100:25`` into (100 kWh in thousandths, 25 cents per kWh)."""
    head, _, tail = text.partition(":")
    if not tail:
        raise click.BadParameter("a tier looks like 100:25 for 100 kWh at 25 cents")
    try:
        cents = int(tail)
        boundary = None if head.strip().lower() in ("open", "") else int(head)
    except ValueError as error:
        raise click.BadParameter("a tier looks like 100:25 or open:40") from error
    if boundary is not None and boundary <= 0:
        raise click.BadParameter("a tier boundary must be more than zero kWh")
    return (None if boundary is None else boundary * 1000), cents


@plan.command("add")
@click.option("--code", required=True)
@click.option(
    "--class", "berth_class", required=True, type=click.Choice([c.value for c in BerthClass])
)
@click.option("--season", required=True, type=click.Choice([s.value for s in Season]))
@click.option("--unit", required=True, type=click.Choice([u.value for u in RateUnit]))
@click.option("--amount", required=True, type=MoneyParam(), help="Tariff per unit.")
@click.option("--effective-from", required=True, type=DateParam())
@click.option("--min-nights", default=1, show_default=True, type=int)
@click.option("--liveaboard", default="0.00", show_default=True, type=MoneyParam())
@click.option("--water", default="0.00", show_default=True, type=MoneyParam())
@click.option(
    "--water-per-m3",
    default="0.00",
    show_default=True,
    type=MoneyParam(),
    help="Metered water price per cubic metre; zero bills the flat nightly rate.",
)
@click.option(
    "--included-kwh",
    default=0,
    show_default=True,
    type=int,
    help="Metered kWh included before power is charged.",
)
@click.option(
    "--tier",
    "tiers",
    multiple=True,
    help="Power block as boundary:cents, e.g. 100:25, then open:40.",
)
@click.pass_obj
def add(
    context: AppContext,
    code: str,
    berth_class: str,
    season: str,
    unit: str,
    amount: Money,
    effective_from: date,
    min_nights: int,
    liveaboard: Money,
    water: Money,
    included_kwh: int,
    water_per_m3: Money,
    tiers: tuple[str, ...],
) -> None:
    """Add a tariff for one class, season and billing unit."""
    record = RatePlanRepository(context.connection, context.clock).create(
        code=code,
        berth_class=BerthClass.parse(berth_class),
        season=Season.parse(season),
        unit=RateUnit.parse(unit),
        amount=amount,
        effective_from=effective_from,
        min_nights=min_nights,
        liveaboard_per_night=liveaboard,
        water_per_night=water,
        water_cents_per_m3=water_per_m3.cents,
        power_included_kwh_milli=included_kwh * 1000,
        tiers=[_parse_tier(text) for text in tiers],
        actor=context.require_actor(),
    )
    context.emit(_payload(record), f"rate plan {record.code} added at {record.amount}")


@plan.command("revise")
@click.argument("code")
@click.option("--from", "effective_from", required=True, type=DateParam())
@click.option("--amount", default=None, type=MoneyParam(), help="The new rate.")
@click.option("--liveaboard", default=None, type=MoneyParam())
@click.option("--water", default=None, type=MoneyParam())
@click.option("--min-nights", default=None, type=int)
@click.option("--as", "new_code", default=None, help="The new tariff's code.")
@click.pass_obj
def revise(
    context: AppContext,
    code: str,
    effective_from: date,
    amount: Money | None,
    liveaboard: Money | None,
    water: Money | None,
    min_nights: int | None,
    new_code: str | None,
) -> None:
    """Write next season's version of a tariff."""
    record = revise_plan(
        context.connection,
        context.clock,
        code,
        effective_from=effective_from,
        actor=context.actor,
        amount=amount,
        liveaboard_per_night=liveaboard,
        water_per_night=water,
        min_nights=min_nights,
        new_code=new_code,
    )
    payload = _payload(record.plan)
    payload.update(
        {
            "replaces": record.previous.code,
            "still_on_the_old_rate": record.still_on_the_old_rate,
        }
    )
    context.emit(
        payload,
        f"{record.plan.code} starts {effective_from} at {record.plan.amount}, "
        f"replacing {record.previous.code}; "
        f"{record.still_on_the_old_rate} contract(s) stay on the old rate",
    )


@plan.command("list")
@click.pass_obj
def list_plans(context: AppContext) -> None:
    """List rate plans."""
    records = RatePlanRepository(context.connection, context.clock).list_all()
    body = table(
        ["code", "class", "season", "unit", "amount", "from"],
        [
            [
                r.code,
                r.berth_class.value,
                r.season.value,
                r.unit.value,
                str(r.amount),
                r.effective_from.isoformat(),
            ]
            for r in records
        ],
    )
    context.emit({"plans": [_payload(record) for record in records]}, body)


def _payload(record: RatePlan) -> dict[str, object]:
    return {
        "id": record.id,
        "code": record.code,
        "class": record.berth_class.value,
        "season": record.season.value,
        "unit": record.unit.value,
        "amount_cents": record.amount.cents,
        "min_nights": record.min_nights,
        "effective_from": record.effective_from.isoformat(),
    }
