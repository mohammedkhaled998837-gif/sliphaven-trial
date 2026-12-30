"""The command tree is declared once, and the declaration is checked against the real CLI.

Every module used to search the root for its group by name, which put the shape of the tree in
twenty-four files and made registration order load-bearing. `cli.tree.GROUPS` is the one place the
shape is written down now, and these tests are what keep it honest: a group the CLI builds but the
declaration does not know about, or a declared path that does not exist, fails here.
"""

from __future__ import annotations

import click
import pytest

from sliphaven.cli import tree
from sliphaven.cli.main import _register, cli


@pytest.fixture(scope="module")
def built() -> click.Group:
    _register()
    return cli


def _walk(root: click.Group, path: str) -> click.Group:
    current = root
    for name in path.split("/"):
        found = current.commands.get(name)
        assert isinstance(found, click.Group), f"{path} is declared but not on the tree"
        current = found
    return current


def _groups(root: click.Group, prefix: str = "") -> set[str]:
    found: set[str] = set()
    for name, command in root.commands.items():
        if isinstance(command, click.Group):
            path = f"{prefix}{name}"
            found.add(path)
            found |= _groups(command, f"{path}/")
    return found


def test_every_declared_group_is_on_the_tree(built: click.Group) -> None:
    for path in tree.GROUPS:
        _walk(built, path)


def test_every_group_on_the_tree_is_declared(built: click.Group) -> None:
    undeclared = sorted(_groups(built) - set(tree.GROUPS))
    assert undeclared == [], f"groups on the tree that cli.tree does not declare: {undeclared}"


def test_every_declared_parent_is_declared_itself() -> None:
    for path, parent in tree.GROUPS.items():
        if parent is not None:
            assert parent in tree.GROUPS, f"{path} hangs off {parent}, which is not declared"


def test_a_declared_path_resolves_to_its_group(built: click.Group) -> None:
    assert tree.require(built, "berth").name == "berth"
    assert tree.require(built, "store/item").name == "item"


def test_an_undeclared_path_is_refused(built: click.Group) -> None:
    with pytest.raises(tree.TreeError):
        tree.require(built, "berth/nonsense")


def test_a_declared_group_that_is_not_built_says_which(built: click.Group) -> None:
    empty = click.Group("root")
    with pytest.raises(tree.TreeError):
        tree.require(empty, "berth")
