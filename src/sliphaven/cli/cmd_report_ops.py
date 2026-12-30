"""Operational reports: the berths, the docks and the jobs on them."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing, period_from_options, period_options
from sliphaven.cli.report_agreements import emit_agreements
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.stale import build_stale_report
from sliphaven.domain.reports.unbilled import build_unbilled_report
from sliphaven.domain.reports.waitlist import build_waitlist_report


@report.command("unbilled")
@period_options
@click.pass_obj
def unbilled(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Agreements the invoices for this period do not cover yet."""
    period = period_from_options(month, start, end)
    report = build_unbilled_report(context.connection, period)
    emit_agreements(
        context,
        period,
        report.rows,
        empty="everything in that period has an invoice",
        footer=f"{report.count} unbilled ({report.contracts} contract(s), {report.stays} stay(s))",
        key="unbilled",
    )


@report.command("stale")
@click.option("--on", "day", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--offer-days", default=7, show_default=True, type=int)
@click.pass_obj
def stale(context: AppContext, day: date | None, offer_days: int) -> None:
    """The work that fell through the cracks: drafts, no-shows and dead offers."""
    on = day or context.clock.today()
    report = build_stale_report(context.connection, on, offer_days=offer_days)
    body = listing(
        ["kind", "since", "days", "what"],
        [
            [
                item.kind,
                item.since.isoformat(),
                str(item.days_since(on)),
                f"{item.subject_id}: {item.detail}",
            ]
            for item in report.items
        ],
        "nothing is waiting on anyone",
        footer=(
            f"{len(report.of_kind('contract'))} draft contract(s), "
            f"{len(report.of_kind('stay'))} booking(s) not checked in, "
            f"{len(report.of_kind('offer'))} offer(s) unanswered, "
            f"{len(report.of_kind('papers'))} boat(s) afloat without cover"
        ),
    )
    context.emit(
        {
            "day": on.isoformat(),
            "count": report.count,
            "draft_contracts": len(report.of_kind("contract")),
            "unchecked_in": len(report.of_kind("stay")),
            "dead_offers": len(report.of_kind("offer")),
            "lapsed_cover": len(report.of_kind("papers")),
            "items": [
                {
                    "kind": item.kind,
                    "id": item.subject_id,
                    "since": item.since.isoformat(),
                    "days": item.days_since(on),
                    "detail": item.detail,
                }
                for item in report.items
            ],
        },
        body,
    )


@report.command("waitlist")
@click.option("--on", "day", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def waitlist(context: AppContext, day: date | None) -> None:
    """Who is waiting for a berth, and what is left to sell them."""
    on = day or context.clock.today()
    report = build_waitlist_report(context.connection, context.clock, on, context.fit_policy)
    body = listing(
        ["class", "waiting", "offered", "longest wait", "free berths", "boats per berth"],
        [
            [
                row.berth_class.value,
                str(row.waiting),
                str(row.offered),
                f"{row.longest_wait_days}d",
                str(row.free_berths),
                "-" if row.pressure is None else str(row.pressure),
            ]
            for row in report.by_class
        ],
        "nobody is waiting and nothing is free",
        footer=f"{report.waiting} waiting, {report.offered} with an offer in hand",
    )
    context.emit(
        {
            "day": on.isoformat(),
            "waiting": report.waiting,
            "offered": report.offered,
            "tightest": report.tightest.berth_class.value if report.tightest else None,
            "by_class": [
                {
                    "class": row.berth_class.value,
                    "waiting": row.waiting,
                    "offered": row.offered,
                    "longest_wait_days": row.longest_wait_days,
                    "free_berths": row.free_berths,
                    "pressure": str(row.pressure) if row.pressure is not None else None,
                }
                for row in report.by_class
            ],
        },
        body,
    )
