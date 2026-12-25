# dbt-eta

[![Test](https://github.com/CameronSpilker/dbt-eta/actions/workflows/test.yml/badge.svg)](https://github.com/CameronSpilker/dbt-eta/actions/workflows/test.yml)

**How long is left on this dbt run?** Type `dbt-eta` where you would type `dbt`, and see.

![A dbt build with a live countdown, then a timeline of the run](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/demo.gif)

Free, open source, and all on your computer. [Nothing is collected.](https://github.com/CameronSpilker/dbt-eta/blob/main/PRIVACY.md)

## Try it in one line

This plays a made up run. You do not need dbt or a project, only [uv](https://docs.astral.sh/uv/):

```bash
uvx dbt-eta demo
```

## Install

With uv:

```bash
uv tool install dbt-eta
```

With pipx:

```bash
pipx install dbt-eta
```

With pip:

```bash
pip install dbt-eta
```

It needs Python 3.9 or newer. It installs nothing else, so it cannot clash with
your dbt packages, and it uses whichever `dbt` your terminal finds.

## Use it

Go to your dbt project and run what you always run, with `dbt-eta` in front:

```bash
dbt-eta build
```

Every dbt flag works:

```bash
dbt-eta run --select +orders
dbt-eta build --select tag:daily --exclude stg_events --threads 8
dbt-eta test --select orders
dbt-eta run --full-refresh --target prod
```

See how long something would take, without running it:

```bash
dbt-eta estimate build --select +orders
```

Keep typing `dbt` and get dbt-eta (for bash, use `~/.bashrc`). Commands it has
no view for, like `dbt docs`, go straight to dbt:

```bash
echo 'alias dbt=dbt-eta' >> ~/.zshrc && source ~/.zshrc
```

## What you see

### While it runs

![A run at 47%, with the time left, a square per model, rows, and what is running](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/live.png)

The top stays put, so you can look away and back:

- **The time left**, when it will be done, and the same countdown in your tab's title
- **Models and tests**, one square each: green is done, blue is running
- **What is running now**, how long it usually takes, and which model is holding up the rest

Finished models fill in below, with their rows and the change since last time.
Scroll back through them with the arrow keys, Page Up and Page Down, or the
mouse wheel in most terminals. `g` jumps to the first and `G` back to the latest.

When the run ends, the whole list stays in your terminal like any other output.

### When it ends

![The end of a run: a timeline, and the models worth speeding up](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/finished.png)

The slowest model is not always the one to fix. The orange ones decide how long
the whole run takes, and below them is what speeding each one up would save.

### When something breaks

![A failed run: the error, how to pick up again, and a table that came out empty](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/failed.png)

The error is right there at the end, not buried in the log. "Worth a look"
lists tables that came out empty or lost over half their rows, even when every
test passed.

### Before you run it

![An estimate: about 4 seconds, with a timeline of the plan](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/estimate.png)

## Themes

![The same run as a rocket, a unicorn and a lineage graph](https://raw.githubusercontent.com/CameronSpilker/dbt-eta/main/docs/themes.gif)

Press `t` during a run to try the next one, or pick one here. It is remembered.

```bash
dbt-eta theme          # see them all
dbt-eta theme space    # or basic, dbt, rainbow
```

| Theme | What happens |
| --- | --- |
| `basic` | Calm and still. This is what you start with. |
| `dbt` | Your project's own lineage. Models light up orange as they finish, and sparks run down the lines to what is next. |
| `space` | A rocket crosses the stars to a ringed planet, with a shooting star for every model that finishes. |
| `rainbow` | A unicorn paints its way to a pot of gold. Running models are balloons, finished ones are flowers, and a failure brings rain. |

They need a window at least 72 wide and 24 tall. In a smaller one you get the
same colours without the art. They look best in a terminal with full colour,
such as iTerm2, Ghostty, Windows Terminal or VS Code.

## Try it on a real project

[examples/shop](https://github.com/CameronSpilker/dbt-eta/tree/main/examples/shop) runs on DuckDB, with no warehouse or login:

```bash
git clone https://github.com/CameronSpilker/dbt-eta
cd dbt-eta/examples/shop
python -m venv .venv && source .venv/bin/activate
pip install "dbt-core<2" dbt-duckdb ../..
export DBT_PROFILES_DIR=.

dbt-eta build    # the first run learns the times
dbt-eta build    # now with a countdown
```

## In CI

Logs get dbt's own lines, plus one line of progress every 30 seconds. The exit
code is dbt's, so a failed build still fails.

```yaml
- run: pip install dbt-eta
- run: dbt-eta build --target ci
```

For a countdown there too, keep `~/.cache/dbt-eta` between runs:

```yaml
- uses: actions/cache@v4
  with:
    path: ~/.cache/dbt-eta
    key: dbt-eta-${{ github.run_id }}
    restore-keys: dbt-eta-
```

## Commands

| Type | To |
| --- | --- |
| `dbt-eta build`, `run`, `test`, `seed`, `snapshot` | run it, with the time left |
| `dbt-eta estimate build` | see how long it would take |
| `dbt-eta build --all-logs` | also see every line dbt prints |
| `dbt-eta theme` | see the themes, or pick one |
| `dbt-eta demo` | see it work without dbt |
| `dbt-eta forget` | delete what is saved for this project |

## Which rows it can show

Rows come from what dbt already gets back from your warehouse. dbt-eta never runs
a query of its own.

| Warehouse | You see, on dbt Core 1.x |
| --- | --- |
| BigQuery | rows, and data scanned |
| Snowflake | rows, split into new, changed and deleted for incremental models |
| Postgres, DuckDB | rows |
| Redshift | rows, when it reports them |
| Databricks | no rows, since it does not tell dbt |

Views hold no rows. Only DuckDB has been tested on real runs so far. The rest
follow each dbt adapter's code, so [say so](https://github.com/CameronSpilker/dbt-eta/issues) if one looks off.

## Questions

**Why is there no countdown on my first run?** It learns from past runs. If dbt
left results from your last run in `target/`, you get one right away. If not, the
next run has it.

**Does it slow dbt down?** It added about a tenth of a second in testing. The
planning happens beside dbt, not before it.

**Does it work with dbt v2 (Fusion)?** Yes. The countdown, progress and timeline are
tested on v2 and on dbt Core 1.12. Row counts stay blank on v2, because it does not
report them correctly yet.

**It says it could not find dbt.** Activate the environment dbt is in, then try again.

**How do I remove it?** `dbt-eta forget` in each project, then
`uv tool uninstall dbt-eta`, `pipx uninstall dbt-eta` or `pip uninstall dbt-eta`.

[How the estimate works](https://github.com/CameronSpilker/dbt-eta/blob/main/docs/how-it-works.md) · [Privacy](https://github.com/CameronSpilker/dbt-eta/blob/main/PRIVACY.md) · [Contributing](https://github.com/CameronSpilker/dbt-eta/blob/main/CONTRIBUTING.md) · [MIT license](https://github.com/CameronSpilker/dbt-eta/blob/main/LICENSE)

Not affiliated with dbt Labs.
