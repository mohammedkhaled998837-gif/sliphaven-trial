"""The papers on the boats that run out soon."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.documents import boats_without_cover, build_document_report


@report.command("documents")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--days",
    default=60,
    show_default=True,
    type=click.IntRange(1, 365),
    help="How far ahead to look.",
)
@click.pass_obj
def documents(context: AppContext, as_of: date | None, days: int) -> None:
    """Insurance and survey papers that have lapsed or lapse inside the window, worst first.

    A boat whose cover ran out is a boat the yard is exposed on. The list puts the lapsed papers at
    the top, then the ones running out, with the owner to call, so the office works it before
    something goes wrong rather than after.
    """
    today = as_of or context.clock.today()
    found = build_document_report(context.connection, on=today, window_days=days)
    uncovered = boats_without_cover(context.connection)
    body = (
        table(
            ["expires", "left", "boat", "kind", "owner"],
            [
                [
                    row.expires_on.isoformat(),
                    f"{row.days_left}d" if row.days_left >= 0 else f"{-row.days_left}d ago",
                    f"{row.vessel_name} ({row.registration})",
                    row.kind,
                    row.owner_name,
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "every covering paper on the books is in date for that window"
    )
    if uncovered:
        body = f"{body}\n\nno insurance paper at all: " + ", ".join(
            f"{name} ({owner})" for _vessel, name, owner in uncovered
        )
    context.emit(
        {
            "on": today.isoformat(),
            "window_days": found.window_days,
            "count": found.count,
            "lapsed": len(found.lapsed),
            "uncovered": len(found.uncovered),
            "by_kind": found.by_kind(),
            "documents": [
                {
                    "id": row.document_id,
                    "vessel": row.vessel_id,
                    "vessel_name": row.vessel_name,
                    "registration": row.registration,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "kind": row.kind,
                    "reference": row.reference,
                    "expires_on": row.expires_on.isoformat(),
                    "days_left": row.days_left,
                }
                for row in found.rows
            ],
            "without_cover": [
                {"vessel": vessel, "vessel_name": name, "owner_name": owner}
                for vessel, name, owner in uncovered
            ],
        },
        body,
    )
