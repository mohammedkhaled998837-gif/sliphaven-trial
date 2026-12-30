"""The composition measure has to tell the three kinds of repeated line apart.

The gated ratio counts a parameter written on its own line the same as a
statement copied between two functions. This checks that the split it reports
puts each line in the right bucket, because a report that says "two thirds of
this is real duplication" is worth nothing if the buckets are wrong.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "scripts/duplication.py"


def measure_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("duplication_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["duplication_under_test"] = module
    spec.loader.exec_module(module)
    return module


SHARED = """from __future__ import annotations


def first(
    connection: sqlite3.Connection,
    clock,
    actor: str,
) -> None:
    actor = require_actor(actor)
    rows = connection.execute("SELECT 1").fetchall()
    return None


def second(
    connection: sqlite3.Connection,
    clock,
    actor: str,
) -> None:
    actor = require_actor(actor)
    rows = connection.execute("SELECT 1").fetchall()
    return None
"""


def test_declarations_arguments_and_statements_are_counted_apart(tmp_path: Path) -> None:
    module = measure_module()
    (tmp_path / "one.py").write_text(SHARED, encoding="utf-8")
    declared, passed, stated, repeated = module.composition(tmp_path)
    # `actor: str,` and the closing bracket line are declarations; `clock,` is an
    # argument written on its own line; the rest is logic written twice. The
    # connection parameter lands in the statements bucket because its type
    # carries a digit, which the declaration pattern deliberately does not match.
    assert declared == 2
    assert passed == 1
    assert stated == 4, "the connection line, the actor guard, the query and the return"
    assert dict(repeated)["actor = require_actor(actor)"] == 1


def test_a_comment_or_a_blank_line_is_not_counted(tmp_path: Path) -> None:
    module = measure_module()
    text = "# a note\n\nx = 1\n\n# a note\n\nx = 1\n"
    (tmp_path / "one.py").write_text(text, encoding="utf-8")
    declared, passed, stated, _ = module.composition(tmp_path)
    assert (declared, passed, stated) == (0, 0, 1)


def test_the_composition_adds_up_to_the_gated_number(tmp_path: Path) -> None:
    module = measure_module()
    (tmp_path / "one.py").write_text(SHARED, encoding="utf-8")
    declared, passed, stated, _ = module.composition(tmp_path)
    report = module.measure(tmp_path)
    assert declared + passed + stated == report.filtered_duplicate_lines
