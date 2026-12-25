# dbt-eta

**How long is left on this dbt run?** Type `dbt-eta` where you would type `dbt`, and see.

![A dbt build with a live countdown, then a timeline of the run](docs/demo.gif)

- The time left, and when it will be done
- How many models and tests are finished, one square each
- Rows written by each model, and how that compares with last time
- What is running now, and which model is holding up the rest
- At the end, a timeline, tables that came out empty or lost most of their rows,
  and the models worth speeding up

Everything stays on your computer. [Nothing is collected.](PRIVACY.md)

## Try it

See it on a made up project, with nothing to install or set up but [uv](https://docs.astral.sh/uv/):

```bash
uvx --from git+https://github.com/CameronSpilker/dbt-eta dbt-eta demo
```

## Install

Pick one:

```bash
uv tool install git+https://github.com/CameronSpilker/dbt-eta
pipx install git+https://github.com/CameronSpilker/dbt-eta
pip install git+https://github.com/CameronSpilker/dbt-eta
```

It needs Python 3.9 or newer and has no dependencies, so it cannot clash with
your dbt packages. It uses whichever `dbt` your terminal finds.

## Use

| Type | To |
| --- | --- |
| `dbt-eta build` | run it, with the time left |
| `dbt-eta run -s +orders` | the same, with any flags dbt takes |
| `dbt-eta estimate build -s +orders` | see how long it would take, without running it |
| `dbt-eta demo` | see it work without dbt |
| `dbt-eta forget` | delete what is saved for this project |

Add `--all-logs` to also see every line dbt prints. Errors and warnings always show.

To keep typing `dbt`, add this to your `~/.zshrc` or `~/.bashrc`. Commands
dbt-eta has no view for go straight to dbt.

```bash
alias dbt=dbt-eta
```

## When the first countdown shows

It learns from past runs. If dbt left results from your last run in `target/`,
you get a countdown right away. If not, the first run shows progress and the
next one has the countdown.

## Rows and other details

These come from what dbt already gets back from your warehouse. dbt-eta never
runs a query of its own.

| Warehouse | You see |
| --- | --- |
| BigQuery | rows, and data scanned |
| Snowflake | rows, split into new, changed and deleted for incremental models |
| Postgres, DuckDB | rows |
| Redshift | rows, when it reports them |
| Databricks | no rows, since it does not tell dbt |

Views hold no rows, so they show only their time. Older Snowflake connectors
report no real count for tables, so it is left blank. Only DuckDB has been tested
on real runs so far. The rest follow each dbt adapter's code.

## Would it finish sooner if...

The slowest model is not always the one to fix. dbt-eta works out which models
the whole run waits for, and what speeding each one up would save:

![The end of a run: a timeline, and three models to speed up](docs/shop-end.png)

That is a real run of [examples/shop](examples/shop), which you can try with DuckDB.

## Good to know

- Tested with dbt Core 1.12 on DuckDB. dbt v2 (Fusion) has not been tested yet.
- It adds about a tenth of a second to a run. The planning happens beside dbt, not before it.
- dbt's exit code and `logs/dbt.log` stay the same, so scripts keep working.
- In CI logs it prints dbt's own lines, plus one line of progress every 30 seconds.
- `NO_COLOR` is respected.

[How the estimate works](docs/how-it-works.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

Not affiliated with dbt Labs.
