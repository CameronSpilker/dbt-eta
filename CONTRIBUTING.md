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
