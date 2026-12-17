# Contributing

Keep the runtime dependency-free. A change to comparison semantics should
ship with a small, synthetic counterexample; don't attach production data
or database dumps to issues. For bug reports, include your Keyrift and
Python versions, sqlite3.sqlite_version, two minimal CREATE TABLE/INSERT
scripts and the expected counts.

Use a virtual environment, install the checkout with
`python -m pip install -e .`, and run `python -m unittest discover -s tests -v`.
A pull request that changes the CLI or JSON contract should update the
README, format reference and changelog where applicable. Exit statuses
are part of the public interface.
