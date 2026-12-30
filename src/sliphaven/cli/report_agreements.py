"""One printer for the reports that list agreements.

The meter report and the unbilled report answer the same question in different
words — which agreement, whose, on which berth — so they print through the same
function and cannot drift into different columns or payload keys.
"""

from __future__ import annotations

from collections.abc import Sequence

from sliphaven.cli.kit import AppContext, listing
from sliphaven.domain.reports.agreements import AgreementRow


def emit_agreements(
    context: AppContext,
    period: object,
    rows: Sequence[AgreementRow],
    *,
    empty: str,
    footer: str,
    key: str,
) -> None:
    """Print an agreement list and its payload."""
    body = listing(
        ["kind", "agreement", "berth", "owner"],
        [[row.kind, row.subject_id, row.berth_code, row.owner_name] for row in rows],
        empty,
        footer=footer,
    )
    context.emit(
        {
            "period": str(period),
            "count": len(rows),
            "contracts": sum(1 for row in rows if row.kind == "contract"),
            "stays": sum(1 for row in rows if row.kind == "stay"),
            key: [
                {
                    "kind": row.kind,
                    "id": row.subject_id,
                    "berth": row.berth_code,
                    "owner": row.owner_name,
                }
                for row in rows
            ],
        },
        body,
    )
