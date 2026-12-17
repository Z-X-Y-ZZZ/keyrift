# Keyrift

**Find out which rows changed between two SQLite snapshots, without reading two SQL dumps.**

A nightly import finishes successfully. The old and new tables both have
three rows. Did the import preserve your inventory? Not necessarily:

```text
table: "stock"  key: ["sku"]
added: 1  removed: 1  changed: 1  unchanged: 1
changed columns: {"qty": 1}
```

Keyrift pairs rows by primary key, ignores insertion order, and reports where
the two tables disagree. Use it to check an ETL rewrite, compare a fixture
before and after a migration, or fail CI on unexpected data changes. No
server, extensions, or runtime dependencies. [简体中文](docs/zh-CN.md)

## Try it without installing

From the extracted repository, with **Python 3.10+ and SQLite 3.37+**
(the library used by Python's built-in `sqlite3` module):

```sh
python examples/demo.py
```

This creates two tiny, synthetic databases in a temporary directory and runs
the actual CLI. SKU A-10 changed quantity, B-20 disappeared, and D-40 appeared.
C-30 didn't change once we ignored the import's run ID. The demo opts into
showing SKUs; ordinary reports do not. Nothing is downloaded.

## Use your own snapshots

Install **from this checkout** in a virtual environment, then compare one
table at a time:

```sh
python -m pip install .
keyrift before.sqlite after.sqlite --table stock --ignore run_id
```

Prebuilt wheel users can run
`python -m pip install --no-index --no-deps keyrift-0.1.0-py3-none-any.whl`
from the directory containing the wheel.
`python -m keyrift` and the `keyrift` command use the same entry point.

Want to try more commands without using your own data?

```sh
python examples/demo.py --keep sample-stock
keyrift sample-stock/before.sqlite sample-stock/after.sqlite --table stock --ignore run_id --sample 3
```

The second command exits **1** on purpose. The sample is capped across all
changes, sorted by key, not picked at random. It doesn't stop the count early.
The demo refuses to overwrite an existing directory.

| Status | Meaning | Report |
| --- | --- | --- |
| 0 | Compared successfully; equal under your key and ignore list | stdout |
| 1 | Compared successfully; data differs | stdout |
| 2 | Comparison not valid, e.g. unreadable file, duplicate key, schema mismatch | stderr; no partial report |

### Common patterns

- **CI:** `keyrift old.db new.db --table items --format json > diff.json`.
  Leave the exit code intact to catch both differences and invalid inputs.
  Don't use `|| true` if the check is meant to gate a build.
- **Composite key:** `keyrift old.db new.db --table sales --key shop --key sku`.
  Supply `--key` only to override the declared primary key. Neither NULL nor
  duplicate keys are silently treated as matches.
- **Ignore intentional noise:** repeat `--ignore` for import times, run IDs
  or a known new column. Other missing columns stop the comparison.
- **Investigate locally:** add `--sample 5`. Sample entries expose key values
  and names of changed columns, never the before/after non-key values.
  Keep samples off when keys contain private identifiers.
- **Use from Python:**
  ```python
  from keyrift import DiffError, compare

  report = compare("baseline.db", "candidate.db", table="stock", ignore=["run_id"])
  print(report["counts"], report["changed_columns"])
  ```
  A difference is data, not an exception. Catch `DiffError` for an invalid comparison.

## What Keyrift compares

It compares stored row **values**, not SQL statements, page layouts, indexes,
constraints, or the definition of a migration. Added/removed rows do not
contribute to the changed-column histogram. Column names and text keys are
case-sensitive, even if a database declares `NOCASE`. Non-key values are
type-sensitive (`1` versus `1.0` is a change); numeric keys match by exact
numeric value. [Full comparison and JSON contract →](docs/contract.md)

Both database files are opened read-only. Use consistent snapshots, e.g.
SQLite backup API outputs, not just a copy of the main file from a live WAL
database. There is no atomic snapshot spanning the two inputs. This is a
local comparison tool, not a confidential-data anonymizer or a sandbox for
untrusted database files.

Keyrift walks two key-ordered cursors. Python keeps the current rows,
per-column counters, and your bounded sample, not an in-memory copy of both
tables. SQLite may sort or use temporary disk space when no matching index
is available. Every selected value is read; a huge BLOB is still a huge row.
No rowid fallback, similarity matching, SQL expressions, patch generation, or
automatic writes to resolve a difference.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

See [CONTRIBUTING](CONTRIBUTING.md) for the test conventions. [MIT license](LICENSE).
