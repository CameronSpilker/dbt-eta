"""Everything drawn on the terminal.

A line is a list of (text, style) pairs, so it can be measured and cut to the
width of the window before any colour codes go in.
"""
import datetime
import os
import shutil
import sys
import time

from .facts import count, size, worth_a_look
from .history import kind
from .schedule import best_speedups, simulate

STYLES = {"bold": "1", "dim": "38;5;244", "track": "38;5;238", "accent": "38;5;209", "good": "38;5;78",
          "bad": "1;38;5;203", "warn": "38;5;221", "run": "38;5;81"}
FANCY = {"bar": "━", "track": "━", "cell": "■", "empty": "□", "ok": "✓", "no": "✗", "skip": "–", "dot": "·",
         "spin": "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"}
PLAIN = {"bar": "#", "track": "-", "cell": "#", "empty": ".", "ok": "+", "no": "x", "skip": "-", "dot": "|",
         "spin": "|/-\\"}
GROUPS = [("Seeds", ("seed",)), ("Snapshots", ("snapshot",)), ("Models", ("model",)),
          ("Tests", ("test", "unit_test")), ("Other", ("saved_query", "function"))]


def clock(seconds):
    """Whole seconds, for a countdown."""
    s = int(round(seconds))
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def took(seconds):
    """A finished time, with a decimal while that still says something."""
    return f"{seconds:.1f}s" if seconds < 9.95 else clock(seconds)


def at(seconds_from_now):
    t = datetime.datetime.now() + datetime.timedelta(seconds=seconds_from_now)
    return f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def short(node):
    parts = node.split(".")
    if len(parts) < 3:
        return node
    if parts[0] == "test":
        return parts[2]
    return parts[-1] if parts[0] == "unit_test" else ".".join(parts[2:])


def fit(text, width):
    return text if len(text) <= width else text[: max(width - 2, 1)] + ".."


def plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def cut(line, width):
    out, room = [], width
    for text, style in line:
        if room <= 0:
            break
        out.append((text[:room], style))
        room -= len(text)
    return out


class Look:
    """What this terminal can show."""

    def __init__(self, out):
        enc = (getattr(out, "encoding", "") or "").lower().replace("-", "")
        self.glyphs = FANCY if enc.startswith("utf") else PLAIN
        self.colour = out.isatty() and "NO_COLOR" not in os.environ
        self.tick = 0

    def __getitem__(self, name):
        return self.glyphs[name]

    def spin(self):
        return self["spin"][self.tick % len(self["spin"])]

    def bar(self, share, width, style="accent"):
        full = min(width, max(0, int(round(share * width))))
        return [(self["bar"] * full, style), (self["track"] * (width - full), "track")]

    def paint(self, line):
        if not self.colour:
            return "".join(t for t, _ in line)
        return "".join(f"\x1b[{STYLES[s]}m{t}\x1b[0m" if s and t else t for t, s in line)


def panel(run, look, title, width, height=24):
    """The live view, as lines. Pure apart from the clock."""
    knows = run.can_estimate()
    left, holding = run.left() if knows else (None, None)
    wide = min(width - 4, 96)
    dot = (f"   {look['dot']}   ", "dim")

    share = run.progress(left)
    lines = [[], [("  ", None), (title, "bold")]]
    if run.threads_told:
        lines[-1] += [dot, (plural(run.threads, "thread"), "dim")]
    lines.append([("  ", None), *look.bar(share, max(wide - 6, 10)), (f" {int(share * 100):3d}%", "bold")])
    if run.finished():
        when = [("Finishing up", "bold")]
    elif knows:
        when = [(f"About {clock(left)} left", "bold"), dot, (f"done near {at(left)}", None)]
    elif not run.planned:
        when = [("Working out the time left", "bold")]
    else:
        when = [("Learning your run times", "bold"), dot, ("the next run will have a countdown", "dim")]
    lines.append([("  ", None), *when, dot, (f"{clock(run.elapsed())} so far", "dim")])
    lines.append([])

    shown = 0
    for label, kinds in GROUPS:
        nodes = run.of_kind(*kinds)
        if not nodes:
            continue
        shown += 1
        done = sum(n in run.done for n in nodes)
        row = [(f"  {label:<10}", None), (f"{done:>4}", "bold"), (f" of {len(nodes):<5}", "dim")]
        room = wide - 23
        if len(nodes) <= room:
            gap = " " if len(nodes) * 2 <= room and look["cell"] == "■" else ""
            row += [(look["cell" if n in run.done or n in run.running else "empty"] + gap, colour_of(run, n))
                    for n in nodes]
        else:
            row += look.bar(done / len(nodes), max(room, 5), "good")
        lines.append(row)
    if not shown:
        lines.append([(f"  {len(run.done)} of {run.total} done", None)])
    rows, scanned = run.written()
    if rows or scanned:
        row = [(f"  {'Rows':<10}", None), (f"{count(rows):>4}", "bold"), (" written", "dim")] if rows else [("  ", None)]
        lines.append(row + ([dot] if rows else []) * bool(scanned) + [(f"{size(scanned)} scanned", "dim")] * bool(scanned))
    if run.failed or run.skipped:
        lines.append([("  ", None), (f"{len(run.failed)} failed", "bad"), dot, (f"{len(run.skipped)} skipped", "dim")])
    lines.append([])

    # Holding the run up first, then the longest going.
    going = sorted(run.running, key=lambda n: (n != holding, run.running[n]))
    room = max(1, height - len(lines) - 3)
    name_w = min(max((len(short(n)) for n in going), default=0), max(12, wide - 48))
    bar_w = max(6, min(24, wide - name_w - 40))
    for n in going[:room]:
        lines.append(running_row(run, look, n, n == holding and len(going) > 1, name_w, bar_w))
    if len(going) > room:
        lines.append([(f"    and {len(going) - room} more running", "dim")])
    ahead = [n for n in run.order if n not in run.done and n not in run.running and kind(n) not in ("test", "unit_test")]
    if ahead:
        more = f" and {len(ahead) - 3} more" if len(ahead) > 3 else ""
        lines.append([("    Next: " + ", ".join(short(n) for n in ahead[:3]) + more, "dim")])
    return [cut(line, width - 1) for line in lines[: max(height - 1, 4)]]


def colour_of(run, n):
    if n in run.failed:
        return "bad"
    if n in run.skipped or n in run.warned:
        return "warn"
    if n in run.done:
        return "good"
    return "run" if n in run.running else "track"


def running_row(run, look, n, holding, name_w, bar_w):
    spent = run.clock() - run.running[n]
    row = [("  ", None), (look.spin(), "run"), (f" {fit(short(n), name_w):<{name_w}}  ", "bold" if holding else None)]
    if n in run.guessed or n not in run.estimates:
        return row + [(clock(spent), "dim")]
    usual = run.estimates[n]
    late = spent > max(usual * 1.25, usual + 1)
    row += look.bar(spent / max(usual, 0.1), bar_w, "warn" if late else "run")
    row.append((f"  {clock(spent)} of {clock(usual)}" if not late else f"  {clock(spent)}, usually {clock(usual)}",
                "warn" if late else "dim"))
    return row + ([("  holding up the run", "accent")] if holding else [])


def result_line(run, look, node):
    """What scrolls by when a node ends. Passing tests stay quiet."""
    wide = max((len(short(n)) for n in run.order if kind(n) not in ("test", "unit_test")), default=0)
    name = f"{short(node):<{min(wide, 48)}}"
    if node in run.failed:
        bad = run.facts.get(node, {}).get("failures")
        why = f"failed on {plural(bad, 'row')}" if bad and kind(node) == "test" else "failed"
        return [(f"  {look['no']} {name}  {why}", "bad")]
    if node in run.skipped and kind(node) in ("test", "unit_test"):
        return None  # the model it tests says enough
    if node in run.skipped:
        return [(f"  {look['skip']} {name}  skipped", "dim")]
    if kind(node) in ("test", "unit_test"):
        if node not in run.warned:
            return None
        return [(f"  ! {name}  warned about {plural(run.facts.get(node, {}).get('failures', 0), 'row')}", "warn")]
    time_taken = run.actual.get(node)
    row = [("  ", None), (look["ok"], "good"), (f" {name}", None)]
    said = run.facts.get(node, {})
    row.append((f"  {HOW.get(said.get('how'), said.get('how', '')):<11}", "dim"))
    if time_taken is None:
        return row
    usual = run.estimates.get(node, 0)
    slow = node in run.estimates and node not in run.guessed and time_taken > max(usual * 1.5, usual + 2)
    row.append((f"  {took(time_taken):>7}", "warn" if slow else "dim"))
    row += rows_of(said, run.rows_before.get(node))
    if said.get("bytes"):
        row.append((f"   {size(said['bytes'])} scanned", "dim"))
    if slow:
        row.append((f"   usually {took(usual)}", "warn"))
    return row


HOW = {"materialized_view": "mat. view", "dynamic_table": "dynamic"}


def rows_of(said, before):
    """How many rows, and how that compares."""
    if "rows" not in said:
        return []
    rows = said["rows"]
    out = [(f"   {count(rows):>6}", None), (f" row{'' if rows == 1 else 's'}", "dim")]
    if "new" in said:
        parts = [f"{count(said[k])} {word}" for k, word in (("new", "new"), ("changed", "changed"), ("gone", "deleted"))
                 if said[k]]
        out.append((f"   {', '.join(parts)}", "dim"))
    elif said["how"] in ("incremental", "snapshot"):
        out.append(("   new or changed", "dim"))
    elif worth_a_look(said, before):
        out.append((f"   {'empty' if not rows else f'was {count(before)}'}", "warn"))
    elif before is not None and rows != before:
        out.append((f"   {'+' if rows > before else '-'}{count(abs(rows - before))} since last time",
                    "good" if rows > before else "dim"))
    return out


def timeline(spans, chain, look, width, times=None, limit=12):
    """When each of the longest nodes ran, one bar per row."""
    longest = sorted(spans, key=lambda n: spans[n][1] - spans[n][0], reverse=True)[:limit]
    rows = sorted(longest, key=lambda n: spans[n])
    if not rows:
        return []
    end = max(b for _, b in spans.values()) or 1
    rows = [n for n in rows if spans[n][1] - spans[n][0] >= end * 0.02] or rows
    wide = min(width - 4, 96)
    name_w = min(max(len(short(n)) for n in rows), max(12, wide // 3))
    bar_w = max(10, wide - name_w - 10)
    lines = []
    for n in rows:
        a, b = spans[n]
        first = min(int(a / end * bar_w), bar_w - 1)
        size = max(1, min(int(round((b - a) / end * bar_w)), bar_w - first))
        lines.append([(f"  {fit(short(n), name_w):<{name_w}}  ", None), (look["track"] * first, "track"),
                      (look["bar"] * size, "accent" if n in chain else "good"),
                      (look["track"] * (bar_w - first - size), "track"),
                      (f" {took((times or {}).get(n, b - a)):>7}", "dim")])
    if len(spans) > len(rows):
        lines.append([(f"  The {len(rows)} longest of {len(spans)}.", "dim")])
    return [cut(line, width - 1) for line in lines]


def summary(run, look, width):
    """The card at the end of a run."""
    counts = []
    for label, kinds in GROUPS:
        n = sum(x in run.done and x not in run.skipped for x in run.of_kind(*kinds))
        if n:
            counts.append(plural(n, label.lower().rstrip("s")))
    rows, scanned = run.written()
    if rows:
        counts.append(f"{count(rows)} rows")
    if scanned:
        counts.append(f"{size(scanned)} scanned")
    dot = f"   {look['dot']}   "
    if run.stopped:
        head = [("  ", None), (f"Stopped after {took(run.elapsed())}", "bold")]
        counts = [f"{len(run.actual)} of {run.total} finished"] if run.total else []
    elif run.finished() and not run.failed:
        head = [("  ", None), (look["ok"], "good"), (f" Done in {took(run.elapsed())}", "bold")]
        if run.first_guess is not None:
            counts.append(f"guessed {took(run.first_guess)}")
    elif run.failed:
        head = [("  ", None), (f"{look['no']} {len(run.failed)} failed", "bad"),
                (f" in {took(run.elapsed())}", "bold")]
        if run.skipped:
            counts.append(f"{len(run.skipped)} skipped")
    else:  # dbt gave up early and has said why
        head = [("  ", None), (f"dbt stopped after {took(run.elapsed())}", "bold")]
        counts = [f"{len(run.done)} of {run.total} finished"]
    lines = [[], [*head, *[(dot + c, "dim") for c in counts]]]
    if run.failed and not run.stopped:
        lines.append([("  Once it is fixed, ", None), ("dbt retry", "accent"), (" picks up from here.", None)])
    odd = run.odd()
    if odd:
        lines += [[], [("  Worth a look", "bold")]]
        lines += [[("  ", None), (short(n), "warn"), (f" {why}.", None)] for n, why in odd[:8]]
        if len(odd) > 8:
            lines.append([(f"  and {len(odd) - 8} more", "dim")])
    if len(run.actual) < 2 or run.failed or run.stopped or not run.finished():
        return [cut(line, width - 1) for line in lines] + [[]]
    parents = {n: run.parents.get(n, set()) & run.actual.keys() for n in run.actual}
    _, chain = simulate(run.actual, parents, run.threads)
    lines += [[], [("  Timeline", "bold"), ("   the run's length comes from the ", "dim"), ("orange", "accent"),
                   (" ones", "dim")]]
    if not look.colour:
        lines[-1] = [("  Timeline", "bold")]
    lines.append([])
    lines += timeline(run.spans, set(chain), look, width, run.actual)
    wins = best_speedups(run.actual, parents, run.threads) 
    if wins:
        lines += [[], [("  To finish sooner, start here", "bold")]]
        for saved, node in wins:
            lines.append([("  Make ", None), (short(node), "accent"),
                          (f" twice as fast and the run ends about {took(saved)} sooner.", None)])
    return [cut(line, width - 1) for line in lines] + [[]]


def one_line(run):
    """For CI logs."""
    text = f"[dbt-eta] {len(run.done)} of {run.total} done"
    if run.can_estimate():
        left, holding = run.left()
        text += f", about {clock(left)} left"
        if holding:
            text += f", waiting on {short(holding)}"
    return text


class Screen:
    """Redraws in place on a terminal. In a log, one line every 30 seconds."""

    def __init__(self, out=None, live=None):
        self.out = out or sys.stdout
        if hasattr(self.out, "reconfigure"):
            self.out.reconfigure(errors="replace")
        self.live = (self.out.isatty() and os.environ.get("TERM") != "dumb") if live is None else live
        if self.live and os.name == "nt":
            os.system("")  # turns on colour codes in older Windows consoles
        self.look = Look(self.out)
        self.drawn, self.last, self.held, self.title = 0, time.monotonic(), [], None
        self.spaced, self.shown = False, set()

    def size(self):
        return shutil.get_terminal_size((100, 24))

    def _erase(self):
        return f"\x1b[{self.drawn}A\r\x1b[J" if self.drawn else ""

    def line(self, line):
        """Goes above the panel. Held until the next frame, so nothing flickers."""
        self.held.append(self.look.paint(line))
        if not self.live or not self.drawn:
            self.flush()

    def text(self, text):
        self.line([(text, None)])

    def flush(self):
        if self.held or self.drawn:
            self.out.write(self._erase() + "".join(x + "\n" for x in self.held))
            self.drawn, self.held = 0, []
        self.out.flush()

    def frame(self, lines):
        """One write per frame, with the cursor hidden, so it holds still."""
        body = "".join(x + "\n" for x in self.held) + "".join(self.look.paint(x) + "\n" for x in lines)
        self.out.write("\x1b[?2026h\x1b[?25l" + self._erase() + body + "\x1b[?2026l")
        self.out.flush()
        self.drawn, self.held = len(lines), []
        self.look.tick += 1

    def wait(self, message):
        if self.live and time.monotonic() - self.last >= 0.1:
            self.last = time.monotonic()
            self.frame([[("  ", None), (self.look.spin(), "accent"), (f" {message}", "dim")]])

    def draw(self, run, title):
        now = time.monotonic()
        if now - self.last < (0.1 if self.live else 30):
            return
        self.last = now
        if self.live:
            size = self.size()
            self.frame(panel(run, self.look, title, size.columns, size.lines))
            self.name_tab(f"{int(run.furthest * 100)}% {title}" if not run.can_estimate()
                          else f"{clock(run.left()[0])} left, {title}")
        else:
            self.text(one_line(run))

    def name_tab(self, name):
        """The countdown in the tab's title, for when you are in another one."""
        if name != self.title:
            # 22 and 23 save the title the tab had and put it back
            self.out.write(("" if self.title else "\x1b[22;2t") + f"\x1b]2;{name}\x07")
            self.title = name

    def close(self):
        self.flush()
        if self.live:
            self.out.write("\x1b[?25h" + ("\x1b[23;2t" if self.title else ""))
            self.out.flush()
