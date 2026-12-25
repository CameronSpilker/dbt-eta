"""dbt-eta: run dbt as usual, with the time left on the screen."""
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import __version__, args, demo, themes
from .display import Screen, clock, cut, in_colour, result_line, short, summary, timeline
from .history import History, cache_path, kind
from .run import Run
from .schedule import add_test_edges, play_out, selected_parents

USAGE = """Use dbt-eta in place of dbt:

  dbt-eta build -s +orders            run it, with the time left
  dbt-eta estimate build -s +orders   show how long it would take, and stop
  dbt-eta log                         show the last run as plain dbt printed it
  dbt-eta demo                        see it work, no dbt needed
  dbt-eta forget                      delete what is saved for this project

  --all-logs   also show every line dbt prints

While it runs, or just after, press l to swap to dbt's own log and back.

Any other dbt command is handed to dbt unchanged.
Run times and row counts are saved on this computer. dbt-eta sends nothing anywhere."""

KINDS = {"run": {"model"}, "test": {"test", "unit_test"}, "seed": {"seed"}, "snapshot": {"snapshot"},
         "build": {"model", "test", "unit_test", "seed", "snapshot", "saved_query", "function"}}
TESTS = {"test", "unit_test"}
# Lines the panel or the summary already covers. Anything else dbt says is shown.
COVERED = {"MainReportVersion", "AdapterRegistered", "FoundStats", "Formatting", "ConcurrencyLine", "LogStartLine",
           "FinishedRunningStats", "EndOfRunSummary", "StatsLine", "UnableToPartialParse", "PartialParsingNotEnabled",
           "ArtifactWritten", "CommandCompleted"}

CHATTER = re.compile(r"dbt \d\S*$|Loading \S+$|Waiting for lease on ")  # dbt v2 starting up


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


def plan(dbt, argv, cmd, target_dir):
    """Ask dbt which nodes the command will run, and in what order they can.

    This runs beside the real command, so it works in a folder of its own: two
    dbts writing to one target folder would trip over each other.
    """
    with tempfile.TemporaryDirectory(prefix="dbt-eta-") as mine:
        try:  # dbt's saved parse, which saves doing it again
            shutil.copy(target_dir / "partial_parse.msgpack", mine)
        except OSError:
            pass
        # This extra call is ours, so it should not add to dbt's own usage stats.
        env = {**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
        listed = subprocess.run(
            [dbt, "--quiet", "ls", *args.for_ls(argv), "--output", "json", "--output-keys", "unique_id",
             "--target-path", mine, "--log-path", mine],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", env=env)
        manifest = read_json(Path(mine) / "manifest.json")
    if listed.returncode:
        return {}
    nodes = set()
    for line in listed.stdout.splitlines():
        try:
            nodes.add(json.loads(line)["unique_id"])
        except (ValueError, KeyError, TypeError):
            continue
    info = manifest.get("nodes", {})
    nodes = {n for n in nodes if kind(n) in KINDS[cmd]
             and info.get(n, {}).get("config", {}).get("materialized") != "ephemeral"}
    parents = selected_parents(nodes, manifest.get("parent_map", {}))
    return add_test_edges(parents, lambda n: kind(n) in TESTS) if cmd == "build" else parents


def wanted(line):
    """dbt v1 writes a space after each colon and v2 does not."""
    debug = '"level": "debug"' in line or '"level":"debug"' in line
    return not debug or '"name": "NodeFinished"' in line or '"name":"NodeFinished"' in line


class Planner(threading.Thread):
    """Plans in the background. `result` is None until it is ready."""

    def __init__(self, *given):
        super().__init__(daemon=True)
        self.given, self.result = given, None
        self.start()

    def run(self):
        try:
            self.result = plan(*self.given)
        except Exception:  # no countdown is better than no run
            self.result = {}


def stream(dbt, argv, run, screen, title, everything, planner, history):
    """Run dbt and follow along. Returns its exit code."""
    extra = ["--log-format", "json"]
    if not args.has(argv, "--log-level"):
        extra += ["--log-level", "debug"]  # where dbt puts row counts; show() keeps the rest quiet
    if not args.has(argv, "--log-format-file") and "DBT_LOG_FORMAT_FILE" not in os.environ:
        extra += ["--log-format-file", "default"]  # keep logs/dbt.log as it always is
    child = subprocess.Popen([dbt, *argv, *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1)
    lines = queue.Queue()

    def pump():
        for line in child.stdout:
            # Most debug lines are SQL. Dropping them unread keeps this quick.
            if wanted(line):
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
            if planner and planner.result is not None:
                run.plan(planner.result, *history.estimate(planner.result))
                planner = None
            try:
                line = lines.get(timeout=0.05)
                if line is None:
                    break
                show(line.rstrip("\n"), run, screen, everything, stopping)
            except queue.Empty:
                pass
            if run.begun:
                screen.draw(run, title, "Stopping dbt" if stopping else None)
            else:
                screen.wait("Stopping dbt" if stopping else "Starting dbt")
        if planner:  # a run so short that it beat its own plan
            planner.join(10)
            if planner.result and not stopping:
                run.plan(planner.result, *history.estimate(planner.result))
                run.first_guess = None
        screen.finish()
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
            screen.heard("", line)
            screen.text(line)
        return
    run.handle(event)
    if info.get("level") != "debug":
        screen.heard(str(info.get("ts", ""))[11:19], info.get("msg", ""))
    if stopping:
        return  # dbt logs a long traceback here; logs/dbt.log keeps it
    name = info.get("name", "")
    node = ((event.get("data") or {}).get("node_info") or {}).get("unique_id")
    if screen.live and not everything:
        # The result comes first and its row count a moment later, in NodeFinished.
        if node in run.done and node not in screen.shown and (name == "NodeFinished" or "Skip" in name):
            screen.shown.add(node)
            mark = result_line(run, screen.look, node)
            if mark:
                screen.line(mark)
        if name == "NodeFinished" or "Skip" in name or (name.startswith("Log") and name.endswith("Result")):
            return  # said above; the details of a failure come at the end and are shown
        said = str(info.get("msg", "")).strip()
        if name in COVERED or not said or (name == "Generic" and CHATTER.match(said)):
            return
        if run.finished() and not screen.spaced:
            screen.spaced = True
            screen.line([])
        for part in str(info["msg"]).splitlines():
            screen.text("  " + part)
        return
    if info.get("level") == "debug":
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
    if argv[0] in {"theme", "themes"}:
        return choose_theme(argv[1:])
    screen = Screen()
    try:
        if argv == ["demo"]:
            demo.play(screen)
            return 0
        return with_dbt(argv, screen)
    finally:
        screen.close()


def choose_theme(wanted):
    if wanted and wanted[0] not in themes.THEMES:
        print(f"There is no {wanted[0]} theme. Pick one of: {', '.join(themes.THEMES)}", file=sys.stderr)
        return 2
    if wanted:
        try:
            themes.save(wanted[0])
        except OSError as e:
            print(f"dbt-eta could not save that: {e}", file=sys.stderr)
            return 1
    now, screen = themes.current(), Screen()
    if wanted and now != wanted[0]:
        print(f"Saved, but DBT_ETA_THEME is set to {now}, and that comes first.", file=sys.stderr)
    columns = min(screen.size().columns - 1, 100)
    for name in wanted[:1] or themes.THEMES:
        look = screen.look
        look.wear(name)
        screen.line([])
        if look.scene and columns >= 71:
            for line in look.scene.draw(columns, 9, demo.moment(look), 4.2):
                screen.line(line)
            continue
        row = [(f"  {name:<9}", "bold"), *look.bar(0.6, 30), (f"  {look.theme['about']}", "dim")]
        screen.line(cut(row, columns))
    screen.line([])
    screen.text("  Yours from now on. Try it: dbt-eta demo" if wanted else
                f"  You have {now}. Pick another: dbt-eta theme space. Or press t during a run.")
    screen.line([])
    return 0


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
    if argv[:1] == ["log"]:
        return say_log(project, argv, screen)

    dbt = os.environ.get("DBT_ETA_DBT") or shutil.which("dbt")
    if not dbt:
        print("dbt-eta could not find dbt. Activate the environment it is in, or try: dbt-eta demo", file=sys.stderr)
        return 127
    cmd = args.command(argv)
    if cmd not in args.COMMANDS or args.has(argv, "--log-format", "-q", "--quiet", "-h", "--help"):
        if only_estimate:
            print("estimate works with build, run, test, seed and snapshot.", file=sys.stderr)
            return 2
        if os.name == "posix":  # become dbt, so there is nothing in between
            os.execv(dbt, [dbt, *argv])
        return subprocess.call([dbt, *argv])

    target_dir = project / (args.value(argv, "--target-path") or os.environ.get("DBT_TARGET_PATH") or "target")
    history = History(saved, args.has(argv, "-f", "--full-refresh"))
    history.seed(read_json(target_dir / "run_results.json"))
    threads = args.value(argv, "--threads")
    threads = int(threads) if threads and threads.isdigit() else history.threads
    planner = Planner(dbt, argv, cmd, target_dir)
    partial = args.has(argv, "--empty", "--sample")  # not real runs, so nothing to learn or compare
    run = Run({}, {}, set(), threads, rows_before={} if partial else history.rows)
    if only_estimate:
        while planner.is_alive():
            screen.wait("Planning the run")
            planner.join(0.1)
        run.plan(planner.result, *history.estimate(planner.result))
        return say_estimate(run, screen)

    code = stream(dbt, argv, run, screen, f"dbt {cmd}", everything, planner, history)
    ending = []
    if screen.live and (run.begun or run.stopped):
        ending = summary(run, screen.look, screen.size().columns)
        for line in ending:
            screen.line(line)
        if run.begun and not everything and last_log(project, argv):
            screen.line([("  See it as plain dbt: ", "dim"), ("dbt-eta log", "accent")])
            screen.line([])
    elif not screen.live:
        for node, why in run.odd():
            screen.text(f"[dbt-eta] worth a look: {short(node)} {why}")
    if run.begun and not partial:
        remember(run, history)
    if run.begun and not run.stopped:
        screen.linger(f"dbt {cmd}", ending)
    return code


def remember(run, history):
    for node, seconds in run.actual.items():
        history.add(node, seconds)
        said = run.facts.get(node, {})
        if said.get("how") == "table" and "rows" in said:
            history.rows[node] = said["rows"]
    history.threads = run.threads
    try:
        history.save()
    except OSError as e:
        print(f"dbt-eta could not save these times: {e}", file=sys.stderr)


def forget(saved):
    try:
        saved.unlink()
        print("Deleted what was saved for this project.")
    except FileNotFoundError:
        print("Nothing is saved for this project.")
    return 0


def last_log(project, argv):
    """What dbt printed in its last run that built or tested something.

    It comes from dbt's own logs/dbt.log, which has every line with its level,
    so dbt-eta does not have to keep a copy.
    """
    folder = args.value(argv, "--log-path") or os.environ.get("DBT_LOG_PATH") or project / "logs"
    try:
        text = (Path(folder) / "dbt.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for run in reversed(re.split(r"^={10,} .* \| .* ={10,}$", text, flags=re.M)):
        lines, keep = [], False
        for line in run.splitlines():
            found = LOGGED.match(line)
            if found:
                keep = found[2] != "debug"
                line = f"{found[1]}  {found[3]}"
            if keep:
                lines.append(line)
        if any("Concurrency: " in x or " START " in x for x in lines):
            return lines
    return []


LOGGED = re.compile(r"(?:\x1b\[0m)?(\d\d:\d\d:\d\d)\.\d+ \[(\w+) *\] \[[^\]]*\]: ?(.*)")


def say_log(project, argv, screen):
    lines = last_log(project, argv)
    if not lines:
        print("There is no dbt log for this project yet.", file=sys.stderr)
        return 1
    for line in lines:
        screen.line(in_colour(line))
    return 0


def say_estimate(run, screen):
    if not run.parents:
        screen.text("dbt found nothing to run for that selection.")
        return 1
    nodes = f"{run.total} node{'' if run.total == 1 else 's'}"
    if not run.can_estimate():
        screen.text(f"{nodes}, but most have no past times yet. Run it once with dbt-eta first.")
        return 1
    seconds, chain, spans = play_out(run.estimates, run.parents, run.threads, priority=run.priority)
    on = f", {run.threads} at a time" if run.threads > 1 else ", one at a time"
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
    except BrokenPipeError:  # piped into something that stopped reading, like head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)


if __name__ == "__main__":
    entry()
