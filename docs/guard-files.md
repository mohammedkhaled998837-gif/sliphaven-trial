# Guard files

Documents that carry knowledge nothing else in the repository repeats: the
runbook a new maintainer follows at the counter, the command reference the
parity test reads, the threat model that records what was deliberately left out,
and the two inventories that keep this list honest.

Each one has a test that fails when the file disappears, empties, or loses a
heading it is supposed to keep. `tests/test_guard_files.py` holds the markers;
`tests/test_inventory.py` holds the test counts, so a test module cannot be
replaced by a shorter one without the change showing up in review.

| File | What it protects | Guarded by |
| --- | --- | --- |
| `README.md` | Install, quick start and exit codes a new user reads first | `tests/test_guard_files.py` |
| `CHANGELOG.md` | What shipped in each version, including red-gate incidents | `tests/test_guard_files.py` |
| `docs/commands.md` | Every command the CLI offers, compared against the parser | `tests/test_guard_files.py`, `tests/test_cli_documented.py` |
| `docs/runbook.md` | The month, the counter, suspensions, backups | `tests/test_guard_files.py` |
| `docs/threat-model.md` | Trust boundaries and the residual risks that remain | `tests/test_guard_files.py` |
| `docs/architecture.md` | Layer responsibilities, including how tests are organised | `tests/test_guard_files.py` |
| `CONTRIBUTING.md` | The rules a change follows, including how to prove a fix was needed | `tests/test_guard_files.py` |
| `tests/guard_inventory.json` | Every test module and how many tests it holds | `tests/test_inventory.py` |
| `docs/duplication-baseline.md` | The measured duplication figure each release is compared with | `tests/test_guard_files.py` |
| `docs/guard-files.md` | This list: which documents are guarded, and by which test | `tests/test_guard_files.py` |

## Adding a guard

1. Add the file with the headings it must keep.
2. Add it to `GUARDS` in `tests/test_guard_files.py`.
3. Add a row to the table above. The test fails until both are done, by name.

## Removing one

Deleting a guard file is a deliberate act: remove it from `GUARDS`, from this
table, and say why in the CHANGELOG. A guard that no longer protects anything is
worse than none, because it reads as protection.
