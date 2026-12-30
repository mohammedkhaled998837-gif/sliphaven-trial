"""The test suite may only grow.

A test file that is replaced by a shorter one, or a module that disappears in a
merge, leaves every gate green: the surviving files pass and nothing looks for
the missing ones. `guard_inventory.json` records every test module with the
number of test functions it holds, and this module fails when a file is gone or
has fewer tests than it had when the inventory was last written.

Adding a module or adding tests needs no change here: the check is one-sided on
purpose. Removing tests means editing the inventory in the same commit, which is
a line a reviewer can see, and the CHANGELOG says why.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

TESTS = Path(__file__).parent
INVENTORY = TESTS / "guard_inventory.json"


def inventory() -> dict[str, object]:
    return json.loads(INVENTORY.read_text(encoding="utf-8"))


def _functions_in(path: Path) -> int:
    """Test functions defined at module level, which is where this suite keeps them."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return sum(
        1
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )


def test_no_test_module_has_been_deleted() -> None:
    recorded = inventory()["modules"]
    assert isinstance(recorded, dict)
    missing = sorted(name for name in recorded if not (TESTS.parent / name).is_file())
    assert missing == [], f"test modules recorded but gone: {missing}"


def test_no_test_module_lost_tests() -> None:
    recorded = inventory()["modules"]
    assert isinstance(recorded, dict)
    shrunk = {
        name: (count, _functions_in(TESTS.parent / name))
        for name, count in recorded.items()
        if _functions_in(TESTS.parent / name) < int(count)  # type: ignore[arg-type]
    }
    assert shrunk == {}, f"test modules with fewer tests than recorded (was, now): {shrunk}"


def test_every_test_module_is_in_the_inventory() -> None:
    """A new module has to be recorded, so its tests can never vanish unnoticed."""
    recorded = set(inventory()["modules"])  # type: ignore[arg-type]
    on_disk = {f"tests/{path.name}" for path in TESTS.glob("test_*.py")}
    assert sorted(on_disk - recorded) == [], (
        "test modules missing from guard_inventory.json; add them with their test counts"
    )


def test_the_suite_has_not_shrunk_in_total() -> None:
    recorded = inventory()
    assert _functions_in_scope() >= int(recorded["total"])  # type: ignore[arg-type]


def _functions_in_scope() -> int:
    return sum(_functions_in(path) for path in TESTS.glob("test_*.py"))
