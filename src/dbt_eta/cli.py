"""dbt-eta: run dbt as usual, with the time left on the screen."""
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __version__, args, demo
from .display import Screen, clock, result_line, short, summary, timeline
from .history import History, cache_path, kind
from .run import Run
from .schedule import add_test_edges, play_out, selected_parents

USAGE = """Use dbt-eta in place of dbt:

  dbt-eta build -s +orders            run it, with the time left
  dbt-eta estimate build -s +orders   show how long it would take, and stop
  dbt-eta demo                        see it work, no dbt needed
  dbt-eta forget                      delete the times saved for this project

  --all-logs   also show every line dbt prints

Any other dbt command is handed to dbt unchanged.
Run times are saved on this computer. dbt-eta sends nothing anywhere."""

KINDS = {"run": {"model"}, "test": {"test", "unit_test"}, "seed": {"seed"}, "snapshot": {"snapshot"},
         "build": {"model", "test", "unit_test", "seed", "snapshot", "saved_query", "function"}}
TESTS = {"test", "unit_test"}
# Lines the panel or the summary already covers. Anything else dbt says is shown.
COVERED = {"MainReportVersion", "AdapterRegistered", "FoundStats", "Formatting", "ConcurrencyLine", "LogStartLine",
           "FinishedRunningStats", "EndOfRunSummary", "StatsLine", "UnableToPartialParse", "PartialParsingNotEnabled"}


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def find_project(argv):
    given = args.value(argv, "--project-dir") or os.environ.get("DBT_PROJECT_DIR")
    if given:
        return Path(given)
    here = Path.cwd()
    return next((d for d in [here, *here.parents] if (d / "dbt_project.yml").exists()), here)


def plan(dbt, argv, cmd, target_dir, screen):
    """Ask dbt which nodes the command will run, and in what order they can."""
    # This extra call is ours, so it should not add to dbt's own usage stats.
    env = {**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    child = subprocess.Popen(
        [dbt, "--quiet", "ls", *args.for_ls(argv), "--output", "json", "--output-keys", "unique_id"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", env=env)
    said = []
    reader = threading.Thread(target=lambda: said.append(child.stdout.read()), daemon=True)
    reader.start()
    while reader.is_alive():
        screen.wait("Planning the run")
        reader.join(0.1)
    screen.flush()
    if child.wait():
        return {}
    nodes = set()
    for line in said[0].splitlines():
        try:
            nodes.add(json.loads(line)["unique_id"])
        except (ValueError, KeyError, TypeError):
            continue
    manifest = read_json(target_dir / "manifest.json")
    info = manifest.get("nodes", {})
    nodes = {n for n in nodes if kind(n) in KINDS[cmd]
             and info.get(n, {}).get("config", {}).get("materialized") != "ephemeral"}
    parents = selected_parents(nodes, manifest.get("parent_map", {}))
    return add_test_edges(parents, lambda n: kind(n) in TESTS) if cmd == "build" else parents


def stream(dbt, argv, run, screen, title, everything):
    """Run dbt and follow along. Returns its exit code."""
    extra = ["--log-format", "json"]
    if not args.has(argv, "--log-format-file") and "DBT_LOG_FORMAT_FILE" not in os.environ:
        extra += ["--log-format-file", "debug"]  # keep logs/dbt.log as it always is
    child = subprocess.Popen([dbt, *argv, *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1)
    lines = queue.Queue()

    def pump():
        for line in child.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True).start()
    stopping = False

    def stop(number, _frame):
        # Ctrl+C reaches dbt by itself. Either way, stay until dbt has cancelled its queries.
        nonlocal stopping
        stopping = run.stopped = True
        if number == signal.SIGTERM:
            child.terminate()

    before = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        while True:
            try:
                line = lines.get(timeout=0.05)
                if line is None:
                    break
                show(line.rstrip("\n"), run, screen, everything, stopping)
            except queue.Empty:
                pass
            if stopping:
                screen.wait("Stopping dbt")
            elif run.begun:
                screen.draw(run, title)
            else:
                screen.wait("Starting dbt")
        screen.flush()
        code = child.wait()
        return code if code >= 0 else 128 - code  # as a shell reports a signal
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def show(line, run, screen, everything, stopping):
    """Take in one line from dbt, and print what the panel does not say."""
    try:
        event = json.loads(line)
        info = event["info"]
    except (ValueError, KeyError, TypeError):
        if not stopping:
            screen.text(line)
        return
    before = len(run.done)
    run.handle(event)
    if stopping:
        return  # dbt logs a long traceback here; logs/dbt.log keeps it
    name = info.get("name", "")
    if screen.live and not everything:
        if len(run.done) > before:
            mark = result_line(run, screen.look, event["data"]["node_info"]["unique_id"])
            if mark:
                screen.line(mark)
            return
        if name in COVERED or not str(info.get("msg", "")).strip():
            return
        if run.finished() and not screen.spaced:
            screen.spaced = True
            screen.line([])
        for part in str(info["msg"]).splitlines():
            screen.text("  " + part)
        return
    stamp = str(info.get("ts", ""))[11:19]
    for part in str(info.get("msg", "")).splitlines() or [""]:
        screen.text(f"{stamp}  {part}")


def main(argv):
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(USAGE)
        return 0
    if argv == ["--version"]:
        print(f"dbt-eta {__version__}")
        return 0
    screen = Screen()
    try:
        if argv == ["demo"]:
            demo.play(screen)
            return 0
        return with_dbt(argv, screen)
    finally:
        screen.close()


def with_dbt(argv, screen):
    only_estimate = argv[0] == "estimate"
    argv = argv[1:] if only_estimate else argv
    everything = "--all-logs" in argv
    argv = [a for a in argv if a != "--all-logs"]
    target = args.value(argv, "-t", "--target") or os.environ.get("DBT_TARGET")
    project = find_project(argv)
    saved = cache_path(project, target)
    if argv[:1] == ["forget"]:
        return forget(saved)

    dbt = os.environ.get("DBT_ETA_DBT") or shutil.which("dbt")
    if not dbt:
        print("dbt-eta could not find dbt. Activate the environment it is in, or try: dbt-eta demo", file=sys.stderr)
        return 127
    cmd = args.command(argv)
    if cmd not in args.COMMANDS or args.has(argv, "--log-format", "-q", "--quiet", "-h", "--help"):
        if only_estimate:
            print("estimate works with build, run, test, seed and snapshot.", file=sys.stderr)
            return 2
        return subprocess.call([dbt, *argv])

    target_dir = project / (args.value(argv, "--target-path") or os.environ.get("DBT_TARGET_PATH") or "target")
    history = History(saved, args.has(argv, "-f", "--full-refresh"))
    history.seed(read_json(target_dir / "run_results.json"))
    parents = plan(dbt, argv, cmd, target_dir, screen)
    estimates, guessed = history.estimate(parents)
    threads = args.value(argv, "--threads")
    threads = int(threads) if threads and threads.isdigit() else history.threads
    run = Run(parents, estimates, guessed, threads)
    if only_estimate:
        return say_estimate(run, threads, screen)

    code = stream(dbt, argv, run, screen, f"dbt {cmd}", everything)
    if screen.live and (run.begun or run.stopped):
        for line in summary(run, screen.look, screen.size().columns):
            screen.line(line)
    for node, seconds in run.actual.items():
        history.add(node, seconds)
    if run.begun:
        history.threads = run.threads
        try:
            history.save()
        except OSError as e:
            print(f"dbt-eta could not save these times: {e}", file=sys.stderr)
    return code


def forget(saved):
    try:
        saved.unlink()
        print("Deleted the times saved for this project.")
    except FileNotFoundError:
        print("No times are saved for this project.")
    return 0


def say_estimate(run, threads, screen):
    if not run.parents:
        screen.text("dbt found nothing to run for that selection.")
        return 1
    nodes = f"{run.total} node{'' if run.total == 1 else 's'}"
    if not run.can_estimate():
        screen.text(f"{nodes}, but most have no past times yet. Run it once with dbt-eta first.")
        return 1
    seconds, chain, spans = play_out(run.estimates, run.parents, run.threads, priority=run.priority)
    on = f" on {run.threads} thread{'' if run.threads == 1 else 's'}" if threads else ", one at a time"
    slow = max(chain, key=run.estimates.get)
    screen.line([])
    screen.line([("  About ", None), (clock(seconds), "bold"), (f" for {nodes}{on}.", None)])
    screen.line([("  The longest wait is ", None), (short(slow), "accent"), (f", about {clock(run.estimates[slow])}.", None)])
    screen.line([])
    for line in timeline(spans, set(chain), screen.look, screen.size().columns, run.estimates):
        screen.line(line)
    if run.guessed:
        screen.line([(f"  {len(run.guessed)} had no past times, so those are guesses.", "dim")])
    screen.line([])
    return 0


def entry():
    started = time.monotonic()
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print(f"Stopped after {clock(time.monotonic() - started)}.")
        sys.exit(130)


if __name__ == "__main__":
    entry()
