#!/usr/bin/env python3
"""Measure duplication in a Python tree.

Four numbers, because they fail differently:

* non-blank, non-comment lines, so a report can be read as a size;
* exact duplicate lines, raw and after dropping imports, blank lines and
  single-token lines that repeat in every module;
* repeated six-line blocks, which catch copy-paste that is not line identical;
* near-duplicate functions at or above a similarity threshold, which catch the
  same logic written twice with different names.

The script measures; it never edits. ``--fail-over`` turns a measurement into a
gate, and ``--baseline`` compares against a stored measurement so a change can
be judged against the last accepted state.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "build",
    "dist",
    "node_modules",
    ".tox",
    "htmlcov",
}
BLOCK_SIZE = 6
SIMILARITY = 0.80
MIN_FUNCTION_LINES = 6
TRIVIAL_LINES = {"pass", "return", "else:", "try:", "except:", "finally:", '"""'}
# Declarations repeat by nature: every command has a decorator, every record has
# the same frozen dataclass header, every signature repeats its parameter types.
# The statement measure drops those so it counts lines a person wrote twice.
# A bare name or a name passed straight through, as in `clock,` or `actor=actor,`.
# These are parameter lists written one per line, not logic.
PASS_THROUGH = re.compile(r"^[a-z_][a-z_0-9]*(=[a-z_][a-z_0-9.]*)?,$")
DECLARATION_PATTERNS = (
    re.compile(r"^@"),
    re.compile(r"^\)"),
    re.compile(r"^\]"),
    re.compile(r"^[a-z_]+: [A-Za-z_\[\]|. ]+,$"),
    re.compile(r"^(async )?def "),
    re.compile(r"^class "),
)


@dataclass
class FileMeasure:
    path: str
    lines: int
    duplicates: int
    blocks: int


@dataclass
class Report:
    files: list[FileMeasure] = field(default_factory=list)
    total_lines: int = 0
    duplicate_lines: int = 0
    filtered_duplicate_lines: int = 0
    logic_lines: int = 0
    logic_duplicate_lines: int = 0
    repeated_blocks: int = 0
    near_duplicate_pairs: list[tuple[str, str, float]] = field(default_factory=list)

    @property
    def raw_ratio(self) -> float:
        return 0.0 if self.total_lines == 0 else self.duplicate_lines / self.total_lines

    @property
    def filtered_ratio(self) -> float:
        return 0.0 if self.total_lines == 0 else self.filtered_duplicate_lines / self.total_lines

    @property
    def logic_ratio(self) -> float:
        return 0.0 if self.logic_lines == 0 else self.logic_duplicate_lines / self.logic_lines

    def as_dict(self) -> dict[str, object]:
        return {
            "total_lines": self.total_lines,
            "duplicate_lines": self.duplicate_lines,
            "raw_ratio": round(self.raw_ratio, 4),
            "filtered_duplicate_lines": self.filtered_duplicate_lines,
            "filtered_ratio": round(self.filtered_ratio, 4),
            "logic_lines": self.logic_lines,
            "logic_duplicate_lines": self.logic_duplicate_lines,
            "logic_ratio": round(self.logic_ratio, 4),
            "repeated_blocks": self.repeated_blocks,
            "files": [
                {
                    "path": item.path,
                    "lines": item.lines,
                    "duplicates": item.duplicates,
                    "blocks": item.blocks,
                }
                for item in sorted(self.files, key=lambda entry: -entry.duplicates)
            ],
            "near_duplicate_pairs": [
                {"first": first, "second": second, "similarity": round(score, 3)}
                for first, second, score in self.near_duplicate_pairs
            ],
        }


def python_files(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        yield path


def is_comment(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("#") or not stripped


def is_declaration(line: str) -> bool:
    stripped = line.strip()
    return any(pattern.search(stripped) for pattern in DECLARATION_PATTERNS)


def is_trivial(line: str) -> bool:
    stripped = line.strip()
    return (
        not stripped
        or stripped.startswith("#")
        or stripped.startswith(("import ", "from "))
        or stripped in TRIVIAL_LINES
        or len(stripped) <= 3
    )


def measure(root: Path, *, similarity: float = SIMILARITY) -> Report:
    report = Report()
    seen_raw: Counter[str] = Counter()
    seen_filtered: Counter[str] = Counter()
    seen_logic: Counter[str] = Counter()
    block_seen: Counter[tuple[str, ...]] = Counter()
    functions: list[tuple[str, list[str]]] = []
    for path in python_files(root):
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        code = [line for line in lines if not is_comment(line)]
        duplicates = 0
        filtered = 0
        logic_duplicates = 0
        for line in code:
            normalised = line.strip()
            seen_raw[normalised] += 1
            if seen_raw[normalised] > 1:
                duplicates += 1
            if not is_trivial(line):
                seen_filtered[normalised] += 1
                if seen_filtered[normalised] > 1:
                    filtered += 1
            if not is_trivial(line) and not is_declaration(line):
                seen_logic[normalised] += 1
                if seen_logic[normalised] > 1:
                    logic_duplicates += 1
        blocks = 0
        for start in range(0, max(0, len(code) - BLOCK_SIZE + 1)):
            window = tuple(line.strip() for line in code[start : start + BLOCK_SIZE])
            if sum(1 for line in window if not is_trivial(line)) < 3:
                continue
            block_seen[window] += 1
            if block_seen[window] > 1:
                blocks += 1
        report.files.append(
            FileMeasure(
                path=str(path.relative_to(root)),
                lines=len(code),
                duplicates=duplicates,
                blocks=blocks,
            )
        )
        report.total_lines += len(code)
        report.duplicate_lines += duplicates
        report.filtered_duplicate_lines += filtered
        report.logic_lines += sum(
            1 for line in code if not is_trivial(line) and not is_declaration(line)
        )
        report.logic_duplicate_lines += logic_duplicates
        report.repeated_blocks += blocks
        functions.extend(_functions(path, lines))
    report.near_duplicate_pairs = _near_duplicates(functions, similarity)
    return report


def composition(root: Path) -> tuple[int, int, int, list[tuple[str, int]]]:
    """Split the filtered duplicate lines by what kind of line they are.

    A signature repeated in forty files and a statement repeated in forty files
    read the same in the ratio and mean opposite things. Declarations are the
    price of a language with explicit types; repeated statements are code
    written twice. This returns the two counts and the lines that repeat most,
    so a report can say which one the number is made of.
    """
    declarations: Counter[str] = Counter()
    pass_through: Counter[str] = Counter()
    statements: Counter[str] = Counter()
    for path in python_files(root):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if is_comment(line) or is_trivial(line):
                continue
            stripped = line.strip()
            if is_declaration(line):
                declarations[stripped] += 1
            elif PASS_THROUGH.match(stripped):
                pass_through[stripped] += 1
            else:
                statements[stripped] += 1
    declared = sum(count - 1 for count in declarations.values() if count > 1)
    passed = sum(count - 1 for count in pass_through.values() if count > 1)
    stated = sum(count - 1 for count in statements.values() if count > 1)
    repeated = [(line, count - 1) for line, count in statements.most_common(40) if count > 1]
    return declared, passed, stated, repeated


def _functions(path: Path, lines: list[str]) -> list[tuple[str, list[str]]]:
    try:
        tree = ast.parse("\n".join(lines))
    except SyntaxError:
        return []
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            body = [
                line.strip()
                for line in lines[node.lineno - 1 : node.end_lineno or node.lineno]
                if not is_trivial(line)
            ]
            if len(body) >= MIN_FUNCTION_LINES:
                found.append((f"{path}:{node.lineno}:{node.name}", body))
    return found


def _near_duplicates(
    functions: Iterable[tuple[str, list[str]]], threshold: float
) -> list[tuple[str, str, float]]:
    items = list(functions)
    pairs: list[tuple[str, str, float]] = []
    for index, (name, body) in enumerate(items):
        for other_name, other_body in items[index + 1 :]:
            if abs(len(body) - len(other_body)) > max(len(body), len(other_body)) // 2:
                continue
            matcher = SequenceMatcher(None, body, other_body, autojunk=False)
            if matcher.real_quick_ratio() < threshold or matcher.quick_ratio() < threshold:
                continue
            score = matcher.ratio()
            if score >= threshold:
                pairs.append((name, other_name, score))
    pairs.sort(key=lambda pair: -pair[2])
    return pairs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="measure duplication in a Python tree")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument(
        "--fail-over",
        type=float,
        default=None,
        help="exit 1 when the filtered ratio is above this fraction",
    )
    parser.add_argument(
        "--baseline", type=Path, default=None, help="compare against a stored JSON measurement"
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument(
        "--composition",
        action="store_true",
        help="split the filtered duplicates into declaration lines and statements",
    )
    args = parser.parse_args(argv)
    if args.composition:
        declared, passed, stated, repeated = composition(Path(args.root))
        print(f"declaration lines {declared}")
        print(f"argument lines    {passed}")
        print(f"statement lines   {stated}")
        for line, count in repeated[: args.top]:
            print(f"  {count:4d}  {line[:96]}")
        return 0
    report = measure(Path(args.root))
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(f"files            {len(report.files)}")
        print(f"code lines       {report.total_lines}")
        print(f"exact duplicate  {report.duplicate_lines} ({report.raw_ratio:.2%})")
        print(f"filtered         {report.filtered_duplicate_lines} ({report.filtered_ratio:.2%})")
        print(
            f"statements       {report.logic_duplicate_lines} of {report.logic_lines} "
            f"({report.logic_ratio:.2%})"
        )
        print(f"repeated blocks  {report.repeated_blocks}")
        print(f"near duplicates  {len(report.near_duplicate_pairs)}")
        for first, second, score in report.near_duplicate_pairs[: args.top]:
            print(f"  {score:.2f}  {first}  ~  {second}")
    status = 0
    if args.baseline is not None:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        previous = float(baseline.get("filtered_ratio", 0.0))
        if report.filtered_ratio > previous + 1e-9:
            print(
                f"duplication rose from {previous:.2%} to {report.filtered_ratio:.2%}",
                file=sys.stderr,
            )
            status = 1
    if args.fail_over is not None and report.filtered_ratio > args.fail_over:
        print(
            f"duplication {report.filtered_ratio:.2%} is over the {args.fail_over:.2%} ceiling",
            file=sys.stderr,
        )
        status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
