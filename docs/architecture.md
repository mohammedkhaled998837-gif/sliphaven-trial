# Architecture

Sliphaven is layered so that each layer can be reasoned about alone. A rule that
needs a database lives in the domain and takes records; a rule that needs no
database lives in a value object.

```
spec/      declarations: enums, record types, charge lines
  |
store/     SQLite schema, migrations, one repository per aggregate
  |
domain/    fit, availability, pricing, lifecycle, invoicing, deposits, reports, integrity
  |
cli/       argument parsing, one function per command, text and JSON output
```

A module may run to 500 lines and a function to 80. Past that the file is carrying two jobs, and
a new command family belongs in a module of its own.

Dependencies point downwards only. The store imports `spec`; the domain imports
`spec` and `store` (repositories are its data access); the CLI imports
everything. Nothing in `domain/` prints, parses arguments or reads the
environment.

## Value objects

`money.py`, `lengths.py` and `periods.py` hold the three types that everything
else is built from.

- `Money` is integer cents. Addition and subtraction are exact; only `scale`
  and `times_milli` round, and they round half away from zero. `allocate` splits
  an amount across weights without losing a cent.
- Dimensions are integer millimetres, converted from metres through `Decimal`
  and refused if they are finer than a millimetre.
- `DateRange` is half-open: the start day belongs to the range, the end day does
  not. Every night count, overlap test and proration derives from that one
  convention.

## Store

SQLite in WAL mode, foreign keys on, file mode 0600. `connection.transaction`
takes the write lock with `BEGIN IMMEDIATE` before a check-then-write rule reads,
so two processes cannot both see a free berth. Nested calls join the outer
transaction.

Migrations are numbered SQL files inside the package, applied in order, each in
its own transaction with the row that records it. The registry refuses a gap and
refuses a database that is ahead of the build.

Repositories own one aggregate each and return frozen records. Every write
records an audit row through `common.record_audit`, which refuses a blank actor.

Read models that span aggregates are repositories too: `occupancy` gathers every
contract, stay and closure that overlaps a window in one query, and
`suspensions` totals suspended days per contract in SQL rather than in Python.

## Queries

A repository query interpolates a name, never a value. Table names, column lists
and the clause shapes in `Where` are identifiers this codebase fixes; every
value reaches SQLite as a bound parameter. That is why the security scan's
string-built-query rule is switched off for the repository modules in
`pyproject.toml`, and why the review rule is written down here rather than left
to the scanner.

## Domain

- `fit.py` judges a vessel against a berth and returns every reason it failed.
- `availability.py` joins fit with occupancy and ranks the free berths.
- `pricing/` prices power blocks, contract months and stays.
- `invoicing/` turns charges into invoices, posts the ledger, and closes stays.
- `lifecycle.py` holds the allowed state transitions as tables.
- `placement.py` combines fit, availability and state for the two moments that
  commit a berth: contract activation and stay check-in.
- `reports/` builds occupancy, revenue and aging views.

## CLI

`cli/main.py` builds the root group and `cli/options.py` attaches `--json` and
`--actor` to every leaf command, so the flags work in either position. Each
`cmd_*.py` module owns one noun. A command parses, calls the domain and hands the
result to `render.table` or to JSON; it holds no rules.

`AppContext` carries the settings, the clock, the actor, the output mode and one
lazily opened connection that is migrated on first use and closed when the
command ends.

## Testing

Tests are split the same way as the code: value objects, repositories against a
real SQLite file, domain rules against plain records, and behaviour tests that
drive the real entry point and assert on exit codes and JSON payloads.
