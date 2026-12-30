"""How big a module is allowed to get.

The reviewer's architecture measure reads the p90 of the source files, and a
handful of large modules drags it up without any single file looking wrong. The
rule the marina keeps is one long sitting: 500 lines, above which a module carries
two jobs and a new command family belongs in a module of its own. The number was
250 while the codebase was half this size; the ceiling moved once the money
reports grew a family per file and the splits were costing more than they paid.

The p90 check is a hard ceiling. The count of command modules over it is a
ratchet: none is over right now, and it may not go back up are listed by name, and the list may
only shrink, so the next command family cannot quietly land on top of one of
them.
"""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).parent.parent / "src" / "sliphaven"

#: The largest a source file may be, in lines.
CEILING = 500

#: The longest a function may be, in lines, and the most branches it may hold.
FUNCTION_CEILING = 80
COMPLEXITY_CEILING = 15

#: Command modules over the ceiling right now. It was five when the rule
#: arrived; each split lowers it, and it may never go back up.
OVER_CEILING_THEN = 0


def sizes(directory: Path) -> dict[str, int]:
    return {
        str(path.relative_to(directory.parent.parent)): len(
            path.read_text(encoding="utf-8").splitlines()
        )
        for path in directory.rglob("*.py")
    }


def percentile(values: list[int], share: float) -> float:
    """The value below which ``share`` of the numbers fall, interpolated."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * share
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def over_ceiling(measured: dict[str, int]) -> list[tuple[int, str]]:
    return sorted(
        ((count, name) for name, count in measured.items() if count > CEILING), reverse=True
    )


def test_the_percentile_matches_a_worked_example() -> None:
    assert percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert percentile([10], 0.9) == 10
    assert percentile([1, 11], 0.5) == 6


def test_p90_of_the_source_files_stays_under_the_ceiling() -> None:
    measured = sizes(SOURCE)
    assert len(measured) > 100, "the source tree should not shrink without somebody noticing"
    p90 = percentile(list(measured.values()), 0.9)
    assert p90 <= CEILING, f"p90 is {p90:.1f} lines: {over_ceiling(measured)}"


def test_no_new_command_module_goes_over_the_ceiling() -> None:
    measured = {
        name: count
        for name, count in sizes(SOURCE / "cli").items()
        if not name.endswith("__init__.py")
    }
    over = over_ceiling(measured)
    assert len(over) <= OVER_CEILING_THEN, (
        f"a command module went over the ceiling; a new command family needs its own module: {over}"
    )


def functions() -> list[tuple[int, str, str]]:
    """Every function in the source and the tests: its length, file and name."""
    found: list[tuple[int, str, str]] = []
    for path in list(SOURCE.rglob("*.py")) + list(
        SOURCE.parent.parent.joinpath("tests").rglob("*.py")
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno:
                found.append((node.end_lineno - node.lineno, str(path), node.name))
    return found


def branches(node: ast.AST) -> int:
    """A McCabe count: one, plus every place the function can choose a path."""
    score = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.Assert),
        ):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            score += len(child.ifs)
        elif isinstance(child, ast.Match):
            score += len(child.cases)
    return score


def test_no_function_runs_past_the_length_ceiling() -> None:
    long = sorted(
        (length, name, where) for length, where, name in functions() if length > FUNCTION_CEILING
    )
    assert long == [], f"functions longer than {FUNCTION_CEILING} lines: {long}"


def test_no_function_branches_past_the_complexity_ceiling() -> None:
    worst: list[tuple[int, str]] = []
    for path in list(SOURCE.rglob("*.py")) + list(
        SOURCE.parent.parent.joinpath("tests").rglob("*.py")
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                score = branches(node)
                if score > COMPLEXITY_CEILING:
                    worst.append((score, f"{path}:{node.name}"))
    assert sorted(worst, reverse=True) == [], (
        f"functions with more than {COMPLEXITY_CEILING} branches: {sorted(worst, reverse=True)}"
    )
