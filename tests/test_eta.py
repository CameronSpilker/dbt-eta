from dbt_eta import args
from dbt_eta.history import History
from dbt_eta.run import Run
from dbt_eta.schedule import add_test_edges, best_speedups, selected_parents, simulate


def test_parallel_time_is_not_the_sum():
    total, chain = simulate({"a": 3, "b": 5, "c": 2}, {"c": {"a", "b"}}, threads=2)
    assert total == 7 and chain == ["b", "c"]


def test_one_thread_is_the_sum():
    assert simulate({"a": 3, "b": 5, "c": 2}, {"c": {"a", "b"}}, 1)[0] == 10


def test_waiting_for_a_thread_counts():
    assert simulate({"a": 4, "b": 4, "c": 4}, {}, 2)[0] == 8


def test_order_survives_unselected_nodes():
    assert selected_parents({"a", "c"}, {"c": ["b"], "b": ["a"]}) == {"a": set(), "c": {"a"}}


def test_build_waits_for_tests_upstream_only():
    p = {"a": set(), "b": {"a"}, "test.a": {"a"}, "test.ab": {"a", "b"}, "c": {"b"}}
    out = add_test_edges(p, lambda n: n.startswith("test"))
    assert out["b"] == {"a", "test.a"}
    assert "test.ab" in out["c"] and "test.ab" not in out["b"]
    simulated, _ = simulate(dict.fromkeys(p, 1), out, 4)
    assert simulated == 5


def test_speedup_ignores_a_slow_model_nobody_waits_for():
    wins = best_speedups({"slow": 10, "next": 5, "side": 12}, {"slow": set(), "next": {"slow"}, "side": set()}, 2)
    assert [n for _, n in wins] == ["slow", "next"]


def test_ls_gets_the_selection_and_nothing_else():
    argv = ["--log-level", "info", "build", "--select", "a+", "tag:x", "--full-refresh", "--threads", "8",
            "--exclude=b", "-t", "prod", "--fail-fast", "--target-path", "out"]
    assert args.command(argv) == "build"
    assert args.for_ls(argv) == ["--select", "a+", "tag:x", "--exclude=b", "-t", "prod"]


def test_a_target_named_like_a_command():
    assert args.command(["-t", "test", "run"]) == "run"


def test_history_keeps_full_refresh_apart(tmp_path):
    h = History(tmp_path / "h.json")
    for s in (1, 2, 9):
        h.add("model.p.a", s)
    h.save()
    assert History(tmp_path / "h.json").estimate(["model.p.a"]) == ({"model.p.a": 2}, set())
    assert History(tmp_path / "h.json", True).estimate(["model.p.a"])[1] == {"model.p.a"}


def test_broken_history_starts_over(tmp_path):
    (tmp_path / "h.json").write_text("[1")
    assert History(tmp_path / "h.json").times == {}


def event(name, node=None, **data):
    if node:
        data["node_info"] = {"unique_id": node, "node_status": data.pop("status", "success")}
    return {"info": {"name": name}, "data": data}


def test_a_run_from_start_to_end():
    now = [0.0]
    run = Run({"a": set(), "b": {"a"}}, {"a": 10, "b": 5}, set(), clock=lambda: now[0])
    run.handle(event("ConcurrencyLine", num_threads=2, node_count=2))
    run.handle(event("LogStartLine", "a"))
    now[0] = 4
    assert run.left() == (11, "a")
    now[0] = 20  # late: it never claims to be done
    assert run.left()[0] == 7
    run.handle(event("LogModelResult", "a", execution_time=20, status="error"))
    run.handle(event("SkippingDetails", "b", status="skipped"))
    assert run.left() == (0, None) and run.actual == {}


def test_no_time_shown_without_past_runs():
    assert not Run({"a": set()}, {"a": 0}, {"a"}).can_estimate()


def test_learns_from_dbts_last_run(tmp_path):
    h = History(tmp_path / "h.json")
    h.seed({"args": {}, "results": [
        {"unique_id": "model.p.a", "status": "success", "execution_time": 4, "thread_id": "Thread-1"},
        {"unique_id": "model.p.b", "status": "error", "execution_time": 1, "thread_id": "Thread-2"}]})
    assert h.threads == 2
    assert h.estimate(["model.p.a", "model.p.b"]) == ({"model.p.a": 4, "model.p.b": 4}, {"model.p.b"})


def picture(run, **size):
    from io import StringIO
    from dbt_eta.display import Look, panel
    look = Look(StringIO())
    return ["".join(t for t, _ in line) for line in panel(run, look, "dbt build", **{"width": 90, **size})]


def half_done():
    now = [0.0]
    names = [f"model.p.m{i}" for i in range(6)]
    run = Run({n: set() for n in names}, dict.fromkeys(names, 10), set(), clock=lambda: now[0])
    run.handle(event("ConcurrencyLine", num_threads=3, node_count=6))
    for n in names[:3]:
        run.handle(event("LogStartLine", n))
    now[0] = 10
    for n in names[:3]:
        run.handle(event("LogModelResult", n, execution_time=10))
    for n in names[3:5]:
        run.handle(event("LogStartLine", n))
    return run, now


def test_panel_says_time_and_count():
    text = "\n".join(picture(half_done()[0]))
    assert "About 10s left" in text and " 50%" in text and "3 of 6" in text


def test_panel_fits_any_window():
    run, _ = half_done()
    for width in (20, 40, 60, 90, 200):
        for height in (6, 10, 24):
            lines = picture(run, width=width, height=height)
            assert len(lines) < height and max(map(len, lines)) < width


def test_bar_never_goes_back():
    run, now = half_done()
    first = run.progress(run.left()[0])
    now[0] = 40  # the running ones are now very late
    assert run.progress(500) == first and run.progress(0) == 0.99


def test_skips_count_as_done_but_failures_are_kept_apart():
    run, _ = half_done()
    run.handle(event("LogModelResult", "model.p.m3", execution_time=1, status="error"))
    run.handle(event("SkippingDetails", "model.p.m5", status="skipped"))
    assert run.failed == {"model.p.m3"} and run.skipped == {"model.p.m5"} and len(run.done) == 5


def test_no_code_that_could_reach_the_network():
    import ast
    import pathlib
    import dbt_eta
    allowed = {"ast", "datetime", "hashlib", "heapq", "json", "os", "pathlib", "queue", "random", "shutil",
               "re", "signal", "statistics", "subprocess", "sys", "tempfile", "threading", "time"}
    for file in pathlib.Path(dbt_eta.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert {a.name.split(".")[0] for a in node.names} <= allowed, file
            elif isinstance(node, ast.ImportFrom) and not node.level:
                assert node.module.split(".")[0] in allowed, file


def test_stopping_is_not_failing():
    from io import StringIO
    from dbt_eta.display import Look, summary
    run, _ = half_done()
    run.stopped = True
    run.handle(event("LogModelResult", "model.p.m3", execution_time=1, status="error"))
    text = "".join(t for line in summary(run, Look(StringIO()), 90) for t, _ in line)
    assert "Stopped after 10s" in text and "3 of 6 finished" in text and "failed" not in text


def finished(how, failures=0, **said):
    from dbt_eta import facts
    return facts.read({"node_info": {"materialized": how},
                       "run_result": {"adapter_response": said, "num_failures": failures}})


def test_rows_from_each_warehouse():
    assert finished("table", rows_affected=48210.0) == {"how": "table", "rows": 48210}  # DuckDB, Postgres
    assert finished("table", rows_affected="12", bytes_processed="900") == {"how": "table", "rows": 12, "bytes": 900}
    snow = finished("incremental", code="SUCCESS", rows_affected=12, rows_inserted=12, rows_updated=3, rows_deleted=0)
    assert snow["rows"] == 15 and (snow["new"], snow["changed"], snow["gone"]) == (12, 3, 0)


def test_rows_left_out_when_not_real():
    assert "rows" not in finished("table", code="SUCCESS", rows_affected=1)  # older Snowflake
    assert "rows" not in finished("table", code="SUCCESS", rows_affected=0)  # dbt v2
    assert "rows" not in finished("table", rows_affected=-1)  # Redshift
    assert "rows" not in finished("table", query_id="x")  # Databricks
    assert "rows" not in finished("view", rows_affected=1)
    assert "rows" not in finished("test", rows_affected=1)


def test_numbers_read_well():
    from dbt_eta.facts import count, size
    assert [count(n) for n in (0, 9999, 12345, 999_960, 1_840_000, 2_100_000_000)] == \
        ["0", "9,999", "12.3k", "1M", "1.84M", "2.1B"]
    assert count(120_000) == "120k"
    assert [size(n) for n in (900, 1500, 3_100_000_000)] == ["900 B", "1.5 KB", "3.1 GB"]


def test_odd_tables_are_pointed_out():
    from dbt_eta.facts import worth_a_look
    table = lambda n: {"how": "table", "rows": n}
    assert "empty" in worth_a_look(table(0), None) and "had 500 rows" in worth_a_look(table(0), 500)
    assert "down from 500" in worth_a_look(table(200), 500)
    assert worth_a_look(table(0), 0) is None  # it was empty before too
    assert worth_a_look(table(450), 500) is None and worth_a_look(table(9), None) is None
    assert worth_a_look({"how": "incremental", "rows": 0}, None) is None


def test_plan_can_arrive_after_the_start():
    now = [0.0]
    run = Run({}, {}, set(), clock=lambda: now[0])
    run.handle(event("ConcurrencyLine", num_threads=2, node_count=2))
    run.handle(event("LogStartLine", "a"))
    now[0] = 2
    assert not run.can_estimate() and run.total == 2
    run.plan({"a": set(), "b": {"a"}}, {"a": 10, "b": 5}, set())
    assert run.left() == (13, "a") and run.first_guess == 15 and run.total == 2


def test_keeps_the_same_lines_from_dbt_v1_and_v2():
    import json
    from dbt_eta.cli import wanted
    for separators in ((", ", ": "), (",", ":")):
        def line(level, name):
            return json.dumps({"data": {}, "info": {"level": level, "name": name}}, separators=separators)
        assert wanted(line("info", "LogModelResult")) and wanted(line("debug", "NodeFinished"))
        assert not wanted(line("debug", "SQLQuery"))


def test_dbt_v2_starts_without_saying_so():
    run = Run({"a": set(), "b": set()}, {"a": 10, "b": 5}, set(), clock=lambda: 0.0)
    run.handle(event("LogStartLine", "a", total=2))
    run.handle(event("LogStartLine", "b", total=2))
    assert run.begun and run.total == 2 and run.threads == 2 and run.left()[0] == 10
