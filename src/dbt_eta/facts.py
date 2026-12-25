"""What dbt says about a finished node: rows, bytes and failures.

Every warehouse reports something different, and some report nothing. Anything
missing or doubtful is left out rather than guessed.
"""


def whole(value):
    try:
        n = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return n if n >= 0 else None


def read(event_data):
    result = event_data.get("run_result") or {}
    said = result.get("adapter_response") or {}
    how = (event_data.get("node_info") or {}).get("materialized") or ""
    facts = {"how": how}
    if how in ("table", "incremental", "seed", "snapshot"):
        new, changed, gone = (whole(said.get(f"rows_{k}")) for k in ("inserted", "updated", "deleted"))
        rows = whole(said.get("rows_affected"))
        # "SUCCESS 1" from older Snowflake connectors and "SUCCESS 0" from dbt v2
        # mean it worked, not how many rows there are.
        if said.get("code") == "SUCCESS" and rows in (0, 1):
            rows = None
        if new is not None or changed is not None:  # Snowflake's own counts, right even at zero
            rows = (new or 0) + (changed or 0)
        if how != "table" and (new or changed or gone):
            facts.update(new=new or 0, changed=changed or 0, gone=gone or 0)
        if rows is not None:
            facts["rows"] = rows
    if whole(said.get("bytes_processed")):
        facts["bytes"] = whole(said["bytes_processed"])
    if whole(result.get("num_failures")):
        facts["failures"] = whole(result["num_failures"])
    return facts


def why_no_rows(adapter, version):
    """What it would take to see row counts, when no table came with one."""
    if adapter == "snowflake":
        return f"dbt-snowflake {version} does not report them for tables. 1.11.2 and newer do."
    if adapter == "duckdb":
        return "dbt gets them from DuckDB only with dbt-duckdb 1.12 and duckdb 2, or newer."
    return "dbt did not report any for this warehouse."


def count(n):
    """1,234 then 12.3k, 1.84M and 2.1B."""
    if n < 10_000:
        return f"{n:,}"
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        # 999,960 should read 1M, not 1000k
        if n >= size * 0.9995 or letter == "k":
            short = n / size
            text = f"{short:.2f}" if short < 10 else f"{short:.1f}" if short < 100 else f"{short:.0f}"
            return (text.rstrip("0").rstrip(".") if "." in text else text) + letter


def size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000


def worth_a_look(facts, before):
    """A sentence when a table came out empty or lost over half its rows."""
    if facts.get("how") != "table" or "rows" not in facts:
        return None
    rows = facts["rows"]
    if rows == 0 and before != 0:
        return "is empty" + (f", and had {count(before)} rows last time" if before else "")
    if before and rows < before / 2:
        return f"has {count(rows)} rows, down from {count(before)} last time"
    return None
