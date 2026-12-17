# Comparison contract (format version 1)

## Inputs and identity

Compare the same, exactly named ordinary table in each file's main schema.
Views, virtual tables, shadow tables and SQLite's internal tables aren't
accepted. An ordinary table's stored and virtual generated columns are
included unless ignored. Expressions needing unavailable functions or
collations cannot be evaluated. SQLite must decode TEXT as Unicode.
Run against offline, consistent, locally trusted snapshots. Input paths
are filesystem paths, never SQLite URIs supplied by the user.

Both tables must declare identical primary-key names in the same order,
unless explicitly overridden with repeated `--key` options. Keys must be
unique and non-NULL under the comparison rules, even if SQLite accepted
NULLs under a declared primary key. A change of key is a removed row plus
an added row. There is no index or rowid requirement for an explicit key.

Key parts compare left-to-right. Numbers precede TEXT, then BLOB. Integer
and real keys compare by numeric value (1 matches 1.0); strings compare by
exact Unicode code point and BLOBs by bytes. No locale rules, Unicode
normalization, epsilon, or timestamp tolerance is applied. When matching
numeric keys have different representations, samples for changed rows use
the after representation. Non-key values must match in both SQLite storage
class and value; NULL equals NULL. Signed numeric zero is equal within its
storage class. Declared types, constraints and column order aren't compared.

Apart from keys, ignore any column explicitly listed with `--ignore`.
Each ignored column must exist on at least one side; all remaining column
names must match. A key-only comparison is valid and checks membership.

## Example JSON report

```json
{
  "format_version": 1,
  "table": "stock",
  "key": ["sku"],
  "ignored": ["run_id"],
  "counts": {"added": 1, "removed": 1, "changed": 1, "unchanged": 1},
  "changed_columns": {"qty": 1},
  "samples": [
    {"kind": "changed", "key": ["A-10"], "columns": ["qty"]},
    {"kind": "removed", "key": ["B-20"]},
    {"kind": "added", "key": ["D-40"]}
  ]
}
```

The CLI emits one JSON object on one line on success/evaluated differences.
Key order: the declared or requested order, not alphabetical. Samples are
ordered by the complete key, not by change kind. Changed column names and
ignored names are alphabetic. A changed row may increment multiple column
counters. The totals satisfy:

- before rows = removed + changed + unchanged
- after rows = added + changed + unchanged

Set `--sample N` from 0 through 1000 (default 0). Each sample's key is an
array, even for one column. Text and finite numbers use JSON scalars. For
large integer keys use a JSON reader preserving integers. BLOB maps to
`{"blob_hex":"..."}`; non-finite real keys use `{"real":"+inf"}` or
`{"real":"-inf"}`. SQLite normally stores NaN as NULL. A sample limits
row count, **not the byte size of an individual key**. No samples or partial
results are written when a comparison is invalid.

## Operational notes

Input connections use SQLite read-only mode with query-only and trusted
schema off. Readers can take locks. SQLite can need existing WAL/shared
memory sidecars or permission to create them in WAL mode, depending on the
database state. Put finished backups on local storage for repeatable CI.
No timestamps, filenames or execution times are written into a successful
report. Same inputs and options yield the same JSON on repeated runs.
