"""Run the no-install demo, or keep its synthetic databases to try more queries."""

import argparse
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ROWS = {
    "before": [("A-10", 3, "east", 1), ("B-20", 4, "west", 1), ("C-30", 2, "east", 1)],
    "after": [("D-40", 6, "north", 2), ("C-30", 2, "east", 2), ("A-10", 1, "east", 2)],
}


def run(directory):
    for label, rows in ROWS.items():
        db = sqlite3.connect(directory / f"{label}.sqlite")
        try:
            with db:
                db.execute("CREATE TABLE stock (sku TEXT PRIMARY KEY, qty INTEGER, depot TEXT, run_id INTEGER)")
                db.executemany("INSERT INTO stock VALUES (?, ?, ?, ?)", rows)
        finally:
            db.close()
    # Exercise the same public CLI as an installed checkout, without pip or network.
    return subprocess.run(
        [sys.executable, "-m", "keyrift", str(directory / "before.sqlite"),
         str(directory / "after.sqlite"), "--table", "stock", "--ignore", "run_id", "--sample", "3"],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        check=False,
    ).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=Path, metavar="NEW_DIR",
                        help="keep both databases in a new directory (never overwrite)")
    args = parser.parse_args()
    if args.keep:
        try:
            args.keep.mkdir()
        except OSError as exc:
            parser.exit(2, f"Cannot create demo directory: {exc}\n")
        status = run(args.keep)
    else:
        with tempfile.TemporaryDirectory() as directory:
            status = run(Path(directory))
    if status != 1:
        parser.exit(2, f"Unexpected demo status: {status}\n")
    print("Demo OK: keyrift exited 1 because the snapshots differ.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
