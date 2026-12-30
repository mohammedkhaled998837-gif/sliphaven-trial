"""The fleet's papers: what is on file for each boat, and what has run out."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.compliance import build_compliance_report


@report.command("compliance")
@click.option("--on", "day", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--notice-days", default=30, show_default=True, type=int)
@click.pass_obj
def compliance(context: AppContext, day: date | None, notice_days: int) -> None:
    """Boats whose insurance or registration is missing, expired or expiring."""
    on = day or context.clock.today()
    report = build_compliance_report(context.connection, on, notice_days=notice_days)
    body = listing(
        ["vessel", "registration", "paper", "state", "expires", "days left"],
        [
            [
                row.vessel_name,
                row.registration,
                row.kind.value,
                row.state,
                row.expires_on.isoformat() if row.expires_on else "-",
                "-" if row.days_left is None else str(row.days_left),
            ]
            for row in report.rows
        ],
        "every boat on file has its papers",
        footer=(
            f"{len(report.missing)} missing, {len(report.expired)} expired, "
            f"{len(report.expiring)} expiring within {report.notice_days} day(s)"
        ),
    )
    context.emit(
        {
            "day": on.isoformat(),
            "notice_days": report.notice_days,
            "vessels_checked": report.vessels_checked,
            "compliant_vessels": report.compliant_vessels,
            "count": report.count,
            "rows": [
                {
                    "vessel_id": row.vessel_id,
                    "vessel": row.vessel_name,
                    "kind": row.kind.value,
                    "state": row.state,
                    "expires_on": row.expires_on.isoformat() if row.expires_on else None,
                    "days_left": row.days_left,
                }
                for row in report.rows
            ],
        },
        body,
    )


def register() -> None:
    """The commands live on the report group, which this module only fills."""
