# Shop

Twelve small models on DuckDB that keep the computer busy for about 20 seconds,
so there is something to watch. No warehouse or login needed.

```bash
pip install dbt-core dbt-duckdb
pip install git+https://github.com/CameronSpilker/dbt-eta

cd examples/shop
export DBT_PROFILES_DIR=.
dbt-eta build            # the first run learns the times
dbt-eta build            # now with a countdown
dbt-eta estimate build -s +fct_orders
```
