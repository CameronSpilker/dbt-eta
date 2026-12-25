# Contributing

```bash
git clone https://github.com/CameronSpilker/dbt-eta && cd dbt-eta
pip install -e . pytest
pytest
dbt-eta demo
```

Two rules hold throughout: no dependencies, and nothing that uses the network.

The most useful thing to report is a countdown that was well off. Say which
warehouse, how many models and threads, and what it guessed.

`scripts/record.py` makes the pictures in the README.

## Releasing

1. Change `__version__` in `src/dbt_eta/__init__.py` and merge it.
2. On GitHub, make a release with that version as its tag, such as `v0.2.0`.

GitHub then tests it, builds it and publishes it to PyPI. A tag that does not
match the version stops it.
