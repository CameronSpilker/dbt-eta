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
    allowed = {"ast", "datetime", "hashlib", "heapq", "json", "os", "pathlib", "math", "queue", "random", "select", "termios", "msvcrt", "shutil",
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


def test_the_panel_never_changes_height():
    run, now = half_done()
    heights = {len(picture(run))}
    for n in ("model.p.m3", "model.p.m4"):
        now[0] += 5
        run.handle(event("LogModelResult", n, execution_time=5, status="error"))
        heights.add(len(picture(run)))
    run.handle(event("SkippingDetails", "model.p.m5", status="skipped"))
    heights.add(len(picture(run)))
    assert len(heights) == 1


def test_running_models_keep_their_row():
    run, _ = half_done()
    row = {n: i for i, n in enumerate(run.seats) if n}
    run.handle(event("LogModelResult", "model.p.m3", execution_time=1))
    run.handle(event("LogStartLine", "model.p.m5"))
    assert run.seats[row["model.p.m4"]] == "model.p.m4" and run.seats[row["model.p.m3"]] == "model.p.m5"


def test_countdown_ticks_and_ignores_small_changes():
    now = [0.0]
    run = Run({"a": set()}, {"a": 60}, set(), clock=lambda: now[0])
    guess = [60.0]
    run.left = lambda: (guess[0], "a")
    assert run.steady_left() == 60
    now[0], guess[0] = 10, 52  # would have jumped from 50 to 52
    assert run.steady_left() == 50
    guess[0] = 90  # really changed
    assert run.steady_left() == 90


def test_finished_list_scrolls():
    from io import StringIO
    from dbt_eta.display import Look, Screen, finished_list
    log = [[(f"line {i}", None)] for i in range(50)]
    text = lambda back: ["".join(t for t, _ in x) for x in finished_list(log, Look(StringIO()), 80, 12, back, True)]
    assert text(0)[-1] == "line 49" and text(0)[2] == "line 40" and "41 to 50 of 50" in text(0)[1]
    assert text(10)[-1] == "line 39" and "10 newer below" in text(10)[1]
    assert text(999)[2] == "line 0"
    screen = Screen(StringIO(), live=True)
    screen.log = log
    screen.scroll(["up", "up", "down"], 10)
    assert screen.back == 1
    screen.scroll(["top"], 10)
    assert screen.back == 40
    screen.scroll(["bottom"], 10)
    assert screen.back == 0


def test_keys():
    from dbt_eta.keys import moves
    assert moves("\x1b[A\x1bOB\x1b[5~\x1b[6~\x1b[H\x1b[Fjk") == \
        ["up", "down", "page up", "page down", "top", "bottom", "down", "up"]
    assert moves("xyz\x1b[200~") == [] and moves("t") == ["theme"]


def test_a_still_screen_writes_nothing():
    from io import StringIO
    from dbt_eta.display import Screen
    out = StringIO()
    screen = Screen(out, live=True)
    screen.show([[("a", None)], [("b", None)]], (80, 24))
    before = out.getvalue()
    screen.show([[("a", None)], [("b", None)]], (80, 24))
    assert out.getvalue() == before
    screen.show([[("a", None)], [("c", None)]], (80, 24))
    assert "\x1b[2;1Hc" in out.getvalue()[len(before):] and "a" not in out.getvalue()[len(before):]


def test_quick_tests_do_not_flicker_and_the_holder_does_not_hop():
    now = [0.0]
    run = Run({"model.p.a": set(), "model.p.b": set(), "test.p.t": set()},
              {"model.p.a": 9, "model.p.b": 9, "test.p.t": 1}, set(), clock=lambda: now[0])
    for n in ("model.p.a", "model.p.b", "test.p.t"):
        run.handle(event("LogStartLine", n))
    assert run.seated() == ["model.p.a", "model.p.b"]
    who = ["model.p.a"]
    run.left = lambda: (9, who[0])
    assert run.steady_holder() == "model.p.a"
    who[0], now[0] = "model.p.b", 2.0
    assert run.steady_holder() == "model.p.a" and "test.p.t" in run.seated()
    now[0] = 3.1
    assert run.steady_holder() == "model.p.b"


class Terminal:
    """Enough of a terminal for the art to be drawn on."""
    encoding = "utf-8"

    def __init__(self):
        self.said = ""

    def isatty(self):
        return True

    def write(self, text):
        self.said += text

    def flush(self):
        pass


def test_themes_change_the_look_and_never_the_layout(monkeypatch):
    from dbt_eta import themes
    from dbt_eta.display import Look, finished_list, panel, summary
    monkeypatch.delenv("NO_COLOR", raising=False)
    for deep in ("truecolor", ""):
        monkeypatch.setenv("COLORTERM", deep)
        for name in themes.THEMES:
            look = Look(Terminal(), name)
            assert bool(look.scene) == (name != "basic")
            for share in (0, 0.01, 0.5, 0.99, 1):
                for width in (1, 6, 10, 28, 90):
                    assert sum(len(t) for t, _ in look.bar(share, width)) == width
            for width, height in ((72, 24), (100, 30), (240, 70)):
                run, now = half_done()
                heights = set()
                for node, how in ((None, None), ("model.p.m3", "error"), ("model.p.m4", "success")):
                    if node:
                        now[0] += 3
                        run.handle(event("LogModelResult", node, execution_time=3, status=how))
                    lines = panel(run, look, "dbt build", width, height)
                    heights.add(len(lines))
                    lines += finished_list([[("m1", None)]], look, width, height - len(lines), 0, True)
                    assert len(lines) <= height
                    for line in lines:
                        assert sum(len(t) for t, _ in line) <= width
                        assert all(ord(c) < 0x1F000 for t, _ in line for c in t)  # emoji are two columns wide
                        look.paint(line, width)
                assert len(heights) == 1
            assert summary(run, look, 100)


def test_scenes_draw_at_any_size_and_any_point():
    from dbt_eta.scenes import SCENES, Moment
    names = [f"m{i}" for i in range(200)]
    graph = {"order": names, "key": 1, "state": lambda n: ("done", "run", "wait", "bad", "skip")[int(n[1:]) % 5],
             "parents": {n: names[max(0, i - 9):i:4] for i, n in enumerate(names)}}
    for scene in SCENES.values():
        for w, rows in ((71, 9), (100, 13), (300, 13)):
            for share, big, over, failed, g in ((0, "2h 05m", False, 0, None), (0.5, "12m 30s", False, 1, graph),
                                                (1, "0s", True, 0, graph), (0.7, "59s", True, 2, graph)):
                m = Moment(share, big, "dbt build", "x", ("left", "done near 12:44 PM"), [(0, 0), (9, 3.0)], 5, failed, over, g)
                lines = scene().draw(w, rows, m, 1234.5)
                assert len(lines) == rows and all(sum(len(t) for t, _ in line) == w for line in lines)


def test_changing_theme_in_the_middle_of_a_run(tmp_path, monkeypatch):
    from dbt_eta import themes
    from dbt_eta.display import Screen
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DBT_ETA_THEME", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    run, _ = half_done()
    screen = Screen(Terminal(), live=True)
    monkeypatch.setattr(screen.keys, "start", lambda: None)
    monkeypatch.setattr(screen.keys, "read", lambda: ["theme"])
    seen = []
    for _ in range(9):
        screen.draw(run, "dbt build")
        seen.append(screen.look.name)
    screen.close()
    assert set(seen) == set(themes.THEMES) and themes.current() == seen[-1]


def test_choosing_a_theme(tmp_path, monkeypatch, capsys):
    from dbt_eta import cli, themes
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DBT_ETA_THEME", raising=False)
    assert themes.current() == "basic"
    assert cli.main(["theme", "space"]) == 0 and themes.current() == "space"
    assert cli.main(["theme", "nope"]) == 2 and themes.current() == "space"
    assert cli.main(["theme"]) == 0 and "space" in capsys.readouterr().out
    monkeypatch.setenv("DBT_ETA_THEME", "dbt")
    assert themes.current() == "dbt"
    names = ["basic"]
    for _ in themes.THEMES:
        names.append(themes.after(names[-1]))
    assert names[-1] == "basic" and set(names) == set(themes.THEMES)


def test_themes_stay_a_surprise_until_found():
    from dbt_eta.cli import USAGE
    from dbt_eta.display import Look, finished_list
    assert "theme" not in USAGE
    said = {name: "".join(t for line in finished_list([], Look(Terminal(), name), 100, 10, 0, True) for t, _ in line)
            for name in ("basic", "space")}
    assert "theme" not in said["basic"] and "t theme: space" in said["space"]


def test_row_counts_from_snowflake_are_right_at_zero():
    # dbt-snowflake 1.11.2 and newer. Its rows_affected stays 1 for an empty table.
    stats = dict(code="SUCCESS", rows_updated=0, rows_deleted=0)
    assert finished("table", rows_affected=1, rows_inserted=0, **stats)["rows"] == 0
    assert finished("table", rows_affected=1, rows_inserted=1, **stats)["rows"] == 1
    assert finished("table", rows_affected=500, rows_inserted=500, **stats) == {"how": "table", "rows": 500}
    assert "rows" not in finished("table", code="SUCCESS", rows_affected=1, rows_inserted=None)


def test_says_why_there_are_no_row_counts():
    def ended(adapter, **said):
        run = Run({"model.p.a": set()}, {"model.p.a": 1}, set(), clock=lambda: 0.0)
        run.handle({"info": {"name": "AdapterRegistered"}, "data": {"adapter_name": adapter, "adapter_version": "=1.11.0"}})
        run.handle(event("LogStartLine", "model.p.a", total=1))
        run.handle(event("LogModelResult", "model.p.a", execution_time=1))
        run.handle({"info": {"name": "NodeFinished"}, "data": {
            "node_info": {"unique_id": "model.p.a", "materialized": "table"}, "run_result": {"adapter_response": said}}})
        return run.no_rows()
    assert "dbt-snowflake 1.11.0" in ended("snowflake", code="SUCCESS", rows_affected=1)
    assert "duckdb 2" in ended("duckdb") and "this warehouse" in ended("databricks")
    assert ended("duckdb", rows_affected=0) is None


def test_the_same_rows_are_said_to_be_the_same():
    from dbt_eta.display import rows_of
    said = lambda before: "".join(t for t, _ in rows_of({"how": "table", "rows": 5}, before))
    assert "same as last time" in said(5) and "+1 since" in said(4) and "last time" not in said(None)


def test_d_swaps_to_dbts_log_and_back(monkeypatch):
    from dbt_eta.display import Screen
    from dbt_eta.keys import moves
    assert moves("d") == ["log"] and moves("l1") == []
    run, _ = half_done()
    screen, typed = Screen(Terminal(), live=True, theme="basic"), []
    monkeypatch.setattr(screen, "size", lambda: (100, 30))
    monkeypatch.setattr(screen.keys, "start", lambda: None)
    monkeypatch.setattr(screen.keys, "read", lambda: [typed.pop()] if typed else [])
    screen.draw(run, "dbt build")
    screen.line([("ours", None)])
    for i in range(50):
        screen.heard("12:00:00", f"{i} of 50 OK created [\x1b[32mSUCCESS\x1b[0m]")

    def shown(key):
        typed.append(key)
        screen.draw(run, "dbt build")
        return "\n".join(screen.drawn)
    assert "49 of 50" in shown("log") and "ours" not in shown("up")
    assert screen.back == 1
    screen.heard("12:00:00", "one more")
    assert screen.back == 2  # stay on what was being read
    assert "ours" in shown("log") and "of 50 OK" not in "\n".join(screen.drawn)
    shown("log")
    screen.out.said = ""
    screen.close()
    assert "49 of 50" in screen.out.said and "ours" not in screen.out.said  # keeps the one on show


def test_dbts_last_run_is_read_from_its_own_log(tmp_path):
    from dbt_eta.cli import last_log
    assert last_log(tmp_path, []) == []
    rule = "=" * 30
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "dbt.log").write_text(
        f"{rule} 20:00:00.000001 | aaa {rule}\n20:00:00.1 [info ] [MainThread]: 1 of 1 START old\n"
        f"{rule} 20:01:00.000001 | bbb {rule}\n"
        "\x1b[0m20:01:00.1 [info ] [MainThread]: Concurrency: 4 threads\n"
        "20:01:00.2 [debug] [Thread-1 (]: On model.p.a: create table a\n  as (select secret)\n"
        "20:01:01.3 [error] [Thread-1 (]:   Runtime Error\n  line two\n"
        f"{rule} 20:02:00.000001 | ccc {rule}\n20:02:00.1 [info ] [MainThread]: Installing dbt_utils\n")
    assert last_log(tmp_path, []) == ["20:01:00  Concurrency: 4 threads", "20:01:01    Runtime Error", "  line two"]


def test_swapping_views_after_the_run(monkeypatch):
    from dbt_eta import display
    monkeypatch.setattr(display.time, "sleep", lambda _: None)

    def ended(*typed):
        typed = list(typed)
        screen = display.Screen(Terminal(), live=True, theme="basic")
        monkeypatch.setattr(screen, "size", lambda: (100, 30))
        monkeypatch.setattr(screen.keys, "start", lambda: setattr(screen.keys, "on", True))

        def read():
            screen.keys.pressed = bool(typed)
            return typed.pop(0) if typed else []
        monkeypatch.setattr(screen.keys, "read", read)
        screen.ours = [[("ours", None)]]
        screen.heard("12:00:00", "theirs")
        screen.linger("dbt build", [[("the ending", None)]], seconds=0.05)
        assert not screen.full and not screen.keys.on
        return screen.out.said
    assert "theirs" not in ended() and "theirs" not in ended([])  # nothing pressed, or some other key
    assert "theirs" in ended(["log"], ["quit"]) and "the ending" not in ended(["log"], ["quit"])
    both = ended(["log"], ["log"], ["quit"])
    assert both.index("theirs") < both.index("ours") < both.index("the ending")


def test_quit_does_nothing_during_a_run():
    from dbt_eta.display import Screen
    from dbt_eta.keys import moves
    assert moves("q") == moves("\r") == moves("\x1b") == ["quit"]
    screen = Screen(Terminal(), live=True)
    assert screen.scroll(["quit"], 10) is False


def test_long_lines_in_dbts_log_wrap(monkeypatch):
    from dbt_eta.display import Screen, in_colour, wrap
    message = "20:00:00  " + "x" * 200 + "\x1b[31mTHE END\x1b[0m"
    rows = wrap(in_colour(message), 59)
    assert all(sum(len(t) for t, _ in row) <= 59 for row in rows)
    assert "".join(t for row in rows for t, _ in row if t.strip()) == "20:00:00  " + "x" * 200 + "THE END"
    assert wrap([], 59) == [[]] and wrap(in_colour("x" * 59), 59) == [[("x" * 59, None)]]
    assert len(wrap(in_colour("x" * 30), 1)) == 30
    screen, columns = Screen(Terminal(), live=True), [60]
    monkeypatch.setattr(screen, "size", lambda: (columns[0], 20))
    screen.heard("20:00:00", "y" * 100)
    assert len(screen.dbt_rows()) == 3
    screen.heard("20:00:00", "z")
    assert len(screen.dbt_rows()) == 4
    screen.plain, screen.back = True, 2
    screen.heard("20:00:00", "y" * 100)
    assert screen.back == 5  # held in place by rows, not by lines
    columns[0] = 200
    assert len(screen.dbt_rows()) == 3


def test_a_run_that_ends_on_dbts_log_swaps_to_ours_first(monkeypatch):
    from dbt_eta.display import Screen
    screen, typed = Screen(Terminal(), live=True, theme="basic"), [["log"], ["quit"]]
    monkeypatch.setattr(screen, "size", lambda: (100, 30))
    monkeypatch.setattr(screen.keys, "start", lambda: setattr(screen.keys, "on", True))
    monkeypatch.setattr(screen.keys, "read", lambda: typed.pop(0))
    screen.heard("12:00:00", "theirs")
    screen.ours, screen.plain = [[("ours", None)]], True
    screen.linger("dbt build", [])
    assert "swap to dbt-eta's view" in screen.out.said and "theirs" not in screen.out.said and "ours" in screen.out.said
