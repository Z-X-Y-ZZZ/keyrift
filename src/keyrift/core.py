"""An ordered merge over two independent, read-only SQLite snapshots."""

from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable


class DiffError(ValueError):
    """One of the inputs or the requested comparison is not valid."""


def _ident(name: str) -> str:
    if not isinstance(name, str) or not name or "\0" in name:
        raise DiffError("column and table names must be nonempty strings without NUL")
    return '"' + name.replace('"', '""') + '"'


def _names(values: Iterable[str], label: str) -> tuple[str, ...]:
    if isinstance(values, str):
        raise DiffError(f"{label}: pass a sequence of column names, not a string")
    values = tuple(values)
    for value in values:
        _ident(value)
    if len(set(values)) != len(values):
        raise DiffError(f"duplicate {label} column")
    return values


@contextmanager
def _snapshot(path: str | Path):
    # as_uri quotes literal ?, #, %, etc. Never accept a caller-provided URI.
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=2.0)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db
    finally:
        db.close()


def _schema(db, table, side):
    # table_list distinguishes ordinary tables from virtual and shadow tables.
    rows = db.execute("PRAGMA main.table_list")
    if not any(r[:3] == ("main", table, "table") for r in rows) or table.lower().startswith("sqlite_"):
        raise DiffError(f"{side}: ordinary user table {table!r} not found (names are exact)")
    cols = list(db.execute(f"PRAGMA main.table_xinfo({_ident(table)})"))
    primary = tuple(r[1] for r in sorted(cols, key=lambda r: r[5]) if r[5])
    return {r[1] for r in cols}, primary


def _rank(value):
    # SQLite orders numeric values together, then TEXT, then BLOB; NULL is invalid.
    if isinstance(value, (int, float)):
        return (0, value)
    if isinstance(value, str):
        return (1, value)
    return (2, value)


def _rows(db, table, keys, fields, side):
    # BINARY on UTF-8 DBs permits compatible indexes to serve the ORDER BY.
    # Canonical Unicode order must also work when databases use different encodings.
    coll = "BINARY"
    if db.execute("PRAGMA encoding").fetchone()[0] != "UTF-8":
        coll = "keyrift_unicode"
        db.create_collation(coll, lambda a, b: (a > b) - (a < b))
    order = ", ".join(f"{_ident(k)} COLLATE {coll}" for k in keys)
    cols = ", ".join(_ident(c) for c in keys + fields)
    query = f"SELECT {cols} FROM main.{_ident(table)} ORDER BY {order}"
    previous = None
    for row in db.execute(query):
        key = row[:len(keys)]
        if None in key:
            raise DiffError(f"{side}: NULL in comparison key; choose non-NULL key columns")
        rank = tuple(_rank(v) for v in key)
        if rank == previous:
            raise DiffError(f"{side}: duplicate comparison key; choose a unique --key")
        previous = rank
        yield rank, key, row[len(keys):]


def _json_key(value):
    if isinstance(value, bytes):
        return {"blob_hex": value.hex()}
    if isinstance(value, float) and not math.isfinite(value):
        return {"real": "+inf" if value > 0 else "-inf"}
    return value


def compare(before: str | Path, after: str | Path, *, table: str,
            keys: Iterable[str] | None = None, ignore: Iterable[str] = (),
            sample: int = 0) -> dict[str, Any]:
    """Return a JSON-compatible version-1 report, or raise DiffError.

    Keys default to both tables' declared primary key. The two key-sorted
    streams are compared in one pass. A small optional sample contains key
    values and changed column names, never non-key values.
    """
    if sqlite3.sqlite_version_info < (3, 37):
        raise DiffError("SQLite 3.37 or later is required")
    if type(sample) is not int or not 0 <= sample <= 1000:
        raise DiffError("sample must be an integer from 0 to 1000")
    _ident(table)
    keys = None if keys is None else _names(keys, "key")
    ignore = set(_names(ignore, "ignored"))
    try:
        with _snapshot(before) as left, _snapshot(after) as right:
            lc, lp = _schema(left, table, "before")
            rc, rp = _schema(right, table, "after")
            if keys is None:
                if lp != rp or not lp:
                    raise DiffError("missing or different primary keys; specify --key")
                keys = lp
            if not keys or not set(keys) <= lc & rc:
                raise DiffError("provide at least one key column present on both sides")
            if ignore & set(keys):
                raise DiffError("cannot ignore a comparison key")
            if not ignore <= lc | rc:
                raise DiffError("an ignored column does not exist on either side")
            if (lc - ignore) != (rc - ignore):
                extra = ", ".join(repr(x) for x in sorted((lc ^ rc) - ignore))
                raise DiffError(f"unmatched columns: {extra}; use --ignore if intentional")
            fields = tuple(sorted(lc - ignore - set(keys)))
            counts = dict(added=0, removed=0, changed=0, unchanged=0)
            changed_columns: dict[str, int] = {}
            samples = []
            ls = _rows(left, table, keys, fields, "before")
            rs = _rows(right, table, keys, fields, "after")
            a, b = next(ls, None), next(rs, None)
            while a is not None or b is not None:
                cols = []
                if b is None or (a is not None and a[0] < b[0]):
                    kind, key = "removed", a[1]
                    a = next(ls, None)
                elif a is None or b[0] < a[0]:
                    kind, key = "added", b[1]
                    b = next(rs, None)
                else:
                    cols = [c for c, x, y in zip(fields, a[2], b[2])
                            if type(x) is not type(y) or x != y]
                    for col in cols:
                        changed_columns[col] = changed_columns.get(col, 0) + 1
                    kind, key = ("changed" if cols else "unchanged"), b[1]
                    a, b = next(ls, None), next(rs, None)
                counts[kind] += 1
                if kind != "unchanged" and len(samples) < sample:
                    item = {"kind": kind, "key": [_json_key(v) for v in key]}
                    if cols:
                        item["columns"] = cols
                    samples.append(item)
            return {
                "format_version": 1, "table": table, "key": list(keys),
                "ignored": sorted(ignore), "counts": counts,
                "changed_columns": dict(sorted(changed_columns.items())),
                "samples": samples,
            }
    except sqlite3.OperationalError as exc:
        # Python's sqlite3 decoder includes offending cell bytes in this error.
        if "decode to UTF-8" in str(exc):
            raise DiffError("invalid UTF-8 in a TEXT value; repair the snapshot") from None
        raise DiffError(f"could not compare SQLite inputs: {exc}") from exc
    except (sqlite3.Error, OSError, UnicodeError) as exc:
        raise DiffError(f"could not compare SQLite inputs: {exc}") from exc
