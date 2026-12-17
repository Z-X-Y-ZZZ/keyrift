"""Command-line interface; quiet about row contents unless explicitly asked."""

import argparse
import json
import sys

from . import __version__, DiffError, compare


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False)


def _text(report):
    counts = report["counts"]
    print(f'table: {_json(report["table"])}  key: {_json(report["key"])}')
    print("  ".join(f"{name}: {counts[name]}" for name in ("added", "removed", "changed", "unchanged")))
    if report["changed_columns"]:
        print("changed columns: " + _json(report["changed_columns"]))
    if report["samples"]:
        print("sample (key order):")
        for example in report["samples"]:
            print("  " + _json(example))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="keyrift", description="Compare one table across two SQLite snapshots by key.")
    parser.add_argument("--version", action="version", version=f"keyrift {__version__}")
    parser.add_argument("before", help="original database file")
    parser.add_argument("after", help="candidate database file")
    parser.add_argument("--table", required=True, help="exact name of an ordinary table")
    parser.add_argument("--key", action="append", dest="keys", metavar="COLUMN",
                        help="override the primary key; repeat for a composite key")
    parser.add_argument("--ignore", action="append", default=[], metavar="COLUMN",
                        help="exclude a non-key column; repeat as needed")
    parser.add_argument("--sample", type=int, default=0, metavar="N",
                        help="include up to N changed/added/removed keys (0-1000; default 0)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        result = compare(args.before, args.after, table=args.table, keys=args.keys,
                         ignore=args.ignore, sample=args.sample)
    except DiffError as exc:
        # Escape control characters before writing diagnostics to a terminal.
        print("keyrift: " + str(exc).encode("unicode_escape").decode("ascii"), file=sys.stderr)
        return 2
    if args.format == "json":
        print(_json(result))
    else:
        _text(result)
    return int(any(result["counts"][name] for name in ("added", "removed", "changed")))
