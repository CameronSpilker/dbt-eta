# Privacy

dbt-eta collects nothing. It has no analytics, no accounts and no update check,
and it contains no code that uses the network. A
[test](tests/test_eta.py) fails if a module that could is ever imported.

## What it saves

One small file per project in `~/.cache/dbt-eta` (or `$XDG_CACHE_HOME/dbt-eta`),
on your computer:

- the ids of your models and tests, such as `model.shop.stg_orders`
- how long each took, for the last five runs
- how many rows each table had last time
- how many threads the last run used

If you pick a theme, its name goes in `~/.config/dbt-eta/theme`.

It never saves SQL, the data in your tables, passwords or connection details. `dbt-eta forget`
deletes the file for the project you are in.

## What dbt itself does

dbt-eta runs the dbt you already have, and dbt sends its own anonymous usage
stats to dbt Labs unless you turn that off. dbt-eta leaves your choice alone. The
one extra call it makes, `dbt ls`, runs with those stats off.

To turn them off for dbt too, add this to `dbt_project.yml`:

```yaml
flags:
  send_anonymous_usage_stats: false
```
