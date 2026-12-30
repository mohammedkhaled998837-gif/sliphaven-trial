# Duplication measurements

A record of what the gate measured, not a source for the gate. The ceiling is
0.25 and it lives in one place only: the `--fail-over` argument in
`.github/workflows/ci.yml`. Nothing here may be read as raising it.

## The two metrics that measure design consistency

The measurement reports five numbers and they do not mean the same thing. Two of
them go UP when a codebase is designed consistently:

- `statements` — how similar the bodies of sibling functions are. A command layer
  written to one pattern, or sixteen repositories that map rows the same way, is
  similar by design.
- `near duplicates` — pairs of sibling functions above 0.80 similarity.

Those two are reported in every release note and are not gated. The gate is the
number below.

## The gated number

- filtered duplicate lines: **6493 (27.33%)** against a ceiling of 25%.
- repeated six-line blocks: 226 — the cross-file copy-paste the metric exists to catch.

**The gate is red.**

### What the red number is made of

`python3 scripts/duplication.py . --composition` splits the gated lines by what
they are. On the committed tree it reports:

| Kind | Lines | Share | Examples |
| --- | --- | --- | --- |
| declaration lines | 1209 | 19% | `) -> None:`, `@property`, `@click.pass_obj`, `actor: str,` |
| argument lines | 1038 | 16% | `clock,`, `connection,`, `actor=actor,`, `db=db,` |
| statements | 4246 | 65% | `with pytest.raises(ValidationError):`, `context.emit(`, `actor = require_actor(actor)` |

The first two are the price of a language where every function names its types
and every call names its arguments one per line; they are recorded here so the
number is read for what it is, not so the ceiling can move. The statement share
is where real duplication lives, and it is the only part worth merging: a guard
line, a `pytest.raises` idiom or a one-line audit call repeated in sibling
functions is the pattern working as intended.

Latest measurement on the committed tree:

- code lines: 23278
- exact duplicate lines: 10466 (44.96%)
- statement-level similarity: 5284 of 15971 (33.08%)

Where the residue sits, by duplicated lines:

- `src/sliphaven/store/repositories/invoices.py`: 184 of 360 lines, 0 blocks
- `tests/factories.py`: 163 of 265 lines, 3 blocks
- `src/sliphaven/spec/entities.py`: 148 of 264 lines, 0 blocks
- `src/sliphaven/cli/cmd_stay.py`: 146 of 271 lines, 4 blocks
- `src/sliphaven/store/repositories/stays.py`: 138 of 217 lines, 1 blocks

The repositories are done: every write records its audit through one inherited
call. What is left is test setup, and most of that is now one helper per fixture
type rather than a list of fields at each call site.

How it is being removed, in order:

1. `tests.cli_runner.flags` builds a command line from keyword arguments, and
   `tests.cli_yard` builds the marina and a vessel once for every command test.
2. One marina built once per session and copied per test, instead of rebuilt in
   each module.
3. Per-module setup helpers, so a file names its ids once.

Each slice is measured before and after, and the numbers above are replaced.

### Where the floor is

The statement share is the part worth merging, and it is close to its floor: the
lines that repeat most are the idioms of the design, not copies of logic.
`actor = require_actor(actor)` guards 39 methods, `self.audit(` opens 39 audit
records, `raise ValidationError(` refuses 34 inputs, `context.emit(` answers 66
commands. Each is one line at each site and names the values that differ; a
helper that took those values as arguments would be longer than the line it
replaced.

Statement-level duplication is 5284 of 15971 statement lines (33.08%), so even
reading only statements the number is above the ceiling. The remaining honest
lever is fewer test functions doing the same work: pairs of tests that differ in
one input become one parametrized test, which is how 27.33% has been coming down.
Renaming, merging modules, raising the ceiling or widening the exemptions are all
excluded, and the ceiling stays at 0.25.
