"""The command tree, declared once, so a module never guesses where its group is.

Every command module used to search the root for a group by name and raise if the search came
back empty: ``root.commands.get("berth")``, a type check, then a RuntimeError. That put the shape
of the tree in twenty-four files at once, and made the order modules are registered in load-bearing
in a way nothing declared.

This is the one place the shape lives. A module asks for the group it belongs to by its path, and
the declaration here says which group hangs off which. A group that is not declared cannot be asked
for, and a path that does not resolve fails with the path in the message rather than with the name
of whatever came back wrong.
"""

from __future__ import annotations

from types import MappingProxyType

import click

#: Every group in the CLI and the group it hangs off. A root-level group has no parent.
#: The keys are the paths a module asks for, so ``store/item`` is the item group under store.
GROUPS: MappingProxyType[str, str | None] = MappingProxyType(
    {
        "audit": None,
        "berth": None,
        "berth/hold": "berth",
        "berth/inspection": "berth",
        "berth/finding": "berth",
        "closure": None,
        "contract": None,
        "contract/deposit": "contract",
        "contract/sublet": "contract",
        "db": None,
        "demo": None,
        "dock": None,
        "export": None,
        "fuel": None,
        "fuel/tank": "fuel",
        "import": None,
        "invoice": None,
        "marina": None,
        "meter": None,
        "owner": None,
        "owner/note": "owner",
        "payment": None,
        "payment/plan": "payment",
        "plan": None,
        "remind": None,
        "report": None,
        "stay": None,
        "store": None,
        "store/item": "store",
        "store/item/substitute": "store/item",
        "store/order": "store",
        "store/supplier": "store",
        "vessel": None,
        "vessel/document": "vessel",
        "waitlist": None,
        "water": None,
        "work": None,
        "work/step": "work",
    }
)


class TreeError(RuntimeError):
    """A module asked for a group the tree does not declare, or asked before it was built."""


def _walk(root: click.Group, path: str) -> click.Group:
    """Follow the declared path from the root, one segment at a time."""
    current = root
    for name in path.split("/"):
        found = current.commands.get(name)
        if not isinstance(found, click.Group):
            raise TreeError(f"the group {path!r} is not on the tree yet")
        current = found
    return current


def require(root: click.Group, path: str) -> click.Group:
    """The group at ``path``, which has to be declared here before it can be asked for."""
    if path not in GROUPS:
        raise TreeError(f"the group {path!r} is not declared in cli.tree.GROUPS")
    return _walk(root, path)


def declared_parent(path: str) -> str | None:
    """The parent a group hangs off, or None when it sits on the root."""
    return GROUPS[path]
