import hashlib
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from keyrift import DiffError, compare


class Cases(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a, self.b = [Path(self.temp.name) / f"{n} #%.sqlite" for n in ("a", "b")]

    def make(self, path, rows=(), schema="t(id PRIMARY KEY, v)", *, encoding=None):
        db = sqlite3.connect(path)
        try:
            if encoding:
                db.execute("PRAGMA encoding='UTF-16le'")
            with db:
                db.execute("CREATE TABLE " + schema)
                for row in rows:
                    db.execute("INSERT INTO t VALUES (" + ",".join("?" for _ in row) + ")", row)
        finally:
            db.close()

    def pair(self, a=(), b=(), schema="t(id PRIMARY KEY, v)"):
        self.make(self.a, a, schema)
        self.make(self.b, b, schema)

    def diff(self, **args):
        return compare(self.a, self.b, table="t", **args)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "keyrift", str(self.a), str(self.b),
                               "--table", "t", *args], capture_output=True, text=True)

    def test_empty_equal(self):
        self.pair()
        r = self.diff()
        self.assertEqual(r["counts"], dict(added=0, removed=0, changed=0, unchanged=0))
        self.assertEqual(r["samples"], [])

    def test_merge_all_kinds_and_histogram(self):
        self.pair([(4, 9), (3, 1), (1, 7)], [(4, 9), (2, 6), (3, 2)])
        r = self.diff(sample=2)
        self.assertEqual(r["counts"], dict(added=1, removed=1, changed=1, unchanged=1))
        self.assertEqual(r["changed_columns"], {"v": 1})
        self.assertEqual(r["samples"], [
            {"kind": "removed", "key": [1]}, {"kind": "added", "key": [2]}])

    def test_storage_type_sensitive_fields(self):
        self.pair([(1, 1), (2, None), (3, b"")], [(1, 1.0), (2, ""), (3, "")])
        self.assertEqual(self.diff()["changed_columns"], {"v": 3})

    def test_key_equality_numeric_exact(self):
        self.pair([(1, "x"), (2**53+1, "y")], [(1.0, "x"), (float(2**53), "y")])
        self.assertEqual(self.diff()["counts"], dict(added=1, removed=1, changed=0, unchanged=1))

    def test_typed_key_order_and_specials(self):
        self.pair([], [(b"A", 0), ("abc", 0), (float("inf"), 0), (-2.5, 0)])
        expected = [[-2.5], [{"real": "+inf"}], ["abc"], [{"blob_hex": "41"}]]
        self.assertEqual([s["key"] for s in self.diff(sample=9)["samples"]], expected)
        json.dumps(self.diff(sample=9), allow_nan=False)

    def test_composite_key_declaration_order(self):
        self.pair([("b", 0, 5), ("a", 1, 2)], [("a", 1, 9), ("b", 0, 9)],
                  "t(k TEXT, n INTEGER, v, PRIMARY KEY(n,k)) WITHOUT ROWID")
        r = self.diff(sample=9)
        self.assertEqual(r["key"], ["n", "k"])
        self.assertEqual([s["key"] for s in r["samples"]], [[0, "b"], [1, "a"]])

    def test_ignore_handles_schema_drift(self):
        self.make(self.a, [(1, 2)], "t(id PRIMARY KEY, v)")
        self.make(self.b, [(4, 1, 2)], "t(extra, id PRIMARY KEY, v)")
        with self.assertRaisesRegex(DiffError, "unmatched columns"):
            self.diff()
        self.assertEqual(self.diff(ignore=["extra"])["counts"]["unchanged"], 1)

    def test_missing_pk_and_explicit_key(self):
        self.pair([(0, 9)], [(0, 3)], "t(id, v)")
        with self.assertRaisesRegex(DiffError, "primary keys"):
            self.diff()
        self.assertEqual(self.diff(keys=["id"])["counts"]["changed"], 1)

    def test_incompatible_primary_keys(self):
        self.make(self.a, [], "t(id PRIMARY KEY, v)")
        self.make(self.b, [], "t(id, v PRIMARY KEY)")
        with self.assertRaisesRegex(DiffError, "different primary"):
            self.diff()

    def test_null_key_rejected(self):
        self.pair([(None, "p")], [])
        with self.assertRaisesRegex(DiffError, "before: NULL"):
            self.diff()

    def test_duplicates_checked_beyond_sample(self):
        self.pair([], [(1, 0), (2, 0), (2.0, 9)], "t(id, v)")
        with self.assertRaisesRegex(DiffError, "after: duplicate"):
            self.diff(keys=["id"], sample=1)

    def test_collation_is_exact(self):
        self.pair([("alpha", 1)], [("ALPHA", 1)], "t(id TEXT COLLATE NOCASE PRIMARY KEY, v)")
        self.assertEqual([s["key"] for s in self.diff(sample=2)["samples"]], [["ALPHA"], ["alpha"]])

    def test_cross_encoding_text_order(self):
        rows = [(s, 1) for s in ("Ϣ", "ä", "𐀀", "\ue000", "中", "a\0b", "xx", "a")]
        self.make(self.a, rows, encoding="utf16")
        self.make(self.b, reversed(rows))
        self.assertEqual(self.diff()["counts"]["unchanged"], len(rows))

    def test_identifiers_with_quotes(self):
        for path in (self.a, self.b):
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE "odd "" data" ("a"" b" INTEGER PRIMARY KEY)')
            db.close()
        r = compare(self.a, self.b, table='odd " data')
        self.assertEqual(r["key"], ['a" b'])

    def test_view_not_followed(self):
        for path in (self.a, self.b):
            db = sqlite3.connect(path)
            db.execute("CREATE VIEW t AS SELECT 1 AS id")
            db.close()
        with self.assertRaisesRegex(DiffError, "ordinary user table"):
            self.diff(keys=["id"])

    def test_key_only_comparison(self):
        self.pair([(1, 99)], [(1, 0)])
        self.assertEqual(self.diff(ignore=["v"])["counts"]["unchanged"], 1)

    def test_arguments_validated(self):
        self.pair()
        for args in ({"sample": -1}, {"sample": 1001}, {"sample": True},
                     {"keys": []}, {"keys": ["z"]}, {"ignore": ["z"]},
                     {"keys": ["id", "id"]}, {"ignore": ["id"]}, {"keys": "id"}):
            with self.subTest(args=args), self.assertRaises(DiffError):
                self.diff(**args)

    def test_missing_file_is_not_created(self):
        self.make(self.a)
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertFalse(self.b.exists())
        self.assertEqual(p.stdout, "")

    def test_corrupt_file_returns_input_error(self):
        self.make(self.a)
        self.b.write_text("not a database")
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)

    def test_cli_differences_default_no_key_or_values(self):
        self.pair([("private-key", "private-v")], [("private-key", "another-private-v")])
        p = self.cli()
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stderr, "")
        self.assertNotIn("private", p.stdout)
        self.assertIn("changed: 1", p.stdout)

    def test_cli_json_and_repeatability(self):
        self.pair([(9, "a")], [(9, "b")])
        args = ("--format", "json", "--sample", "1")
        a, b = self.cli(*args), self.cli(*args)
        self.assertEqual(a.returncode, 1)
        self.assertEqual(a.stdout, b.stdout)
        r = json.loads(a.stdout)
        self.assertEqual(r["samples"], [{"kind": "changed", "key": [9], "columns": ["v"]}])
        self.assertEqual(r["format_version"], 1)

    def test_cli_success_and_files_unchanged(self):
        self.pair([(1, b"a")], [(1, b"a")])
        def digests():
            return [hashlib.sha256(p.read_bytes()).digest() for p in (self.a, self.b)]
        before = digests()
        self.assertEqual(self.cli().returncode, 0)
        self.assertEqual(before, digests())

    def test_bad_text_value_not_echoed_to_cli(self):
        self.pair()
        db = sqlite3.connect(self.a)
        with db:
            db.execute("INSERT INTO t VALUES(1, CAST(x'736563726574ff' AS TEXT))")
        db.close()
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertNotIn("secret", p.stderr)

    def test_seeded_reference_diff(self):
        rng = random.Random(8206)
        for _ in range(25):
            maps = [{i: rng.choice([None, 0, 1, "x", b"a"]) for i in rng.sample(range(30), 16)}
                    for _ in range(2)]
            a, b = maps
            self.pair(a.items(), b.items())
            shared = a.keys() & b.keys()
            changed = sum(a[k] != b[k] for k in shared)
            expected = dict(added=len(b.keys() - a.keys()), removed=len(a.keys() - b.keys()),
                            changed=changed, unchanged=len(shared) - changed)
            self.assertEqual(self.diff()["counts"], expected)
            self.a.unlink()
            self.b.unlink()


if __name__ == "__main__":
    unittest.main()
