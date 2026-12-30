"""How a payment plan is printed, shared by the commands that show one.

The schedule is the same table whether it is read out when the plan is agreed, when it
is stretched, or when somebody asks how it stands. Keeping the rendering here means the
three answers cannot drift apart, and it keeps the command module to the commands.
"""

from __future__ import annotations

from sliphaven.cli.kit import table
from sliphaven.domain.instalments import PlanView


def schedule_table(view: PlanView) -> str:
    """The days and amounts of a plan, in the order they fall due."""
    return table(
        ["instalment", "due", "amount"],
        [
            [str(item.ordinal), item.due_on.isoformat(), str(item.amount)]
            for item in view.instalments
        ],
    )


def schedule_payload(view: PlanView) -> dict[str, object]:
    """The same schedule as data, for a caller that reads JSON."""
    return {
        "invoice": view.invoice.number,
        "instalments": [
            {
                "ordinal": item.ordinal,
                "due_on": item.due_on.isoformat(),
                "amount_cents": item.amount.cents,
            }
            for item in view.instalments
        ],
        "total_cents": sum(item.amount.cents for item in view.instalments),
        "reason": view.plan.reason,
    }
