"""Everything drawn on the terminal.

A line is a list of (text, style) pairs, so it can be measured and cut to the
width of the window before any colour codes go in.
"""
import datetime
import os
import re
import shutil
import signal
import sys
import threading
import time

from . import scenes, themes
from .facts import count, size, worth_a_look
from .history import kind
from .keys import Keys
from .schedule import best_speedups, simulate

FANCY = {"bar": "━", "cell": "■", "empty": "□", "ok": "✓", "no": "✗", "skip": "–", "dot": "·", "up": "↑", "down": "↓",
         "spin": "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"}
PLAIN = {"bar": "#", "cell": "#", "empty": ".", "ok": "+", "no": "x", "skip": "-", "dot": "|", "up": "up/", "down": "down",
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
    """What this terminal can show, in the chosen theme."""

    def __init__(self, out, theme="basic"):
        enc = (getattr(out, "encoding", "") or "").lower().replace("-", "")
        self.fancy = enc.startswith("utf")
        self.glyphs = FANCY if self.fancy else PLAIN
        self.colour = out.isatty() and "NO_COLOR" not in os.environ
        self.deep = os.environ.get("COLORTERM") in ("truecolor", "24bit") or "WT_SESSION" in os.environ
        self.tick = 0
        self.wear(theme)

    def wear(self, name):
        self.name, self.theme = name, themes.get(name)
        self.styles, self.codes = dict(self.theme["colours"]), {}
        # The art needs colour and block characters. Without them a theme is only words.
        self.scene = scenes.SCENES[name]() if name in scenes.SCENES and self.colour and self.fancy else None
        self.back = self.theme["back"] if self.colour else None

    def __getitem__(self, name):
        return self.glyphs[name]

    def word(self, text):
        return self.theme["words"].get(text, text)

    def spin(self):
        return self["spin"][self.tick % len(self["spin"])]

    def road(self, start, width, plain=False):
        """Bar still to come. Its pattern is fixed in place, so stars stay put."""
        road = "━" if plain else self.theme["road"]
        road = road if self.fancy else "-"
        return (road * (width // len(road) + 2))[start % len(road):][:width]

    def hue(self, place, style="good"):
        """The colour for the finished thing at this place, from 0 to 1."""
        hues = self.theme["hues"]
        if hues and style != "warn" and self.colour:
            return (hues[min(int(place * len(hues)), len(hues) - 1)], self.back, False)
        return style

    def bar(self, share, width, style="accent", plain=False):
        """How far along something is. A theme may put a rocket at the front."""
        full = min(width, max(0, int(round(share * width))))
        head = self.theme["head"] if self.fancy and not plain and width >= 10 else ""
        if head:
            full = max(full, len(head))  # it waits at the start, all of it in view
        done = full - len(head)
        if self.theme["hues"]:
            line = [(self["bar"], self.hue(i / width, style)) for i in range(done)]
        else:
            line = [(self["bar"] * done, style)]
        return line + [(head, "bold"), (self.road(full, width - full, plain), "track")]

    def code(self, colour, behind=False):
        """The terminal's code for a colour, or for the nearest of its 256."""
        if self.deep:
            return "%d;2;%d;%d;%d" % (48 if behind else 38, *colour)
        steps = (0, 95, 135, 175, 215, 255)
        cube = [0 if v < 72 else min(range(1, 6), key=lambda i: abs(steps[i] - v)) for v in colour]
        near = 16 + 36 * cube[0] + 6 * cube[1] + cube[2]
        if not any(cube) or max(colour) - min(colour) < 14:  # the greys have finer steps
            near = 232 + min(23, max(0, (sum(colour) // 3 - 3) // 10))
        return f"{48 if behind else 38};5;{near}"

    def sgr(self, style):
        """A named style, or (front, back, bold) from a scene."""
        if style not in self.codes:
            if isinstance(style, tuple):
                front, back, bold = style
                parts = ["1"] * bold + ([self.code(front)] if front else [])
                parts += [self.code(back, True)] if back else []
            else:
                parts = [self.styles[style]] if style else []
            self.codes[style] = ";".join(parts)
            if len(self.codes) > 20000:
                self.codes = {}
                return self.sgr(style)
        return self.codes[style]

    def paint(self, line, width=0):
        """A line as text. With a width, it is on the theme's own background and fills it."""
        if not self.colour:
            return "".join(t for t, _ in line)
        if not width or not self.back:
            return "".join(f"\x1b[{self.sgr(s if not self.back or not isinstance(s, tuple) or s[2] or s[1] != self.back else (s[0], None, False))}m{t}\x1b[0m" if s and t else t for t, s in line)
        base = f"\x1b[0;{self.code(self.theme['fore'])};{self.code(self.back, True)}"
        out = "".join(f"{base}{';' + self.sgr(s) if s else ''}m{t}" if not isinstance(s, tuple) else
                      f"\x1b[0;{self.sgr(s)}m{t}" for t, s in line if t)
        return out + base + "m" + " " * (width - sum(len(t) for t, _ in line)) + "\x1b[0m"


def scenery(run, look, title, width, rows, note=None, over=False):
    """The theme's picture, showing where the run is."""
    knows = run.can_estimate()
    left = run.steady_left() if knows and not over else None
    share = run.progress(left)
    if over:
        big = clock(run.elapsed())
        under = (plural(len(run.failed), "failure") if run.failed else "done", "")
    elif note or run.finished():
        big, under = clock(run.elapsed()), (note or "Finishing up", "")
    elif knows:
        big, under = clock(left), ("left", f"done near {at(left)}")
    else:
        big, under = clock(run.elapsed()), ("so far", "learning your run times" if run.planned else "working it out")
    side = [plural(run.threads, "thread")] * bool(run.threads_told) + [f"{int(share * 100)}%"]
    if not over and knows:
        side.insert(0, f"{clock(run.elapsed())} so far")
    running = [(i, (run.clock() - run.running[n]) / max(run.estimates.get(n, 10), 0.5))
               for i, n in enumerate(run.seats) if n in run.running]
    m = scenes.Moment(share, big, title, "   ".join(side), under, running,
                      sum(kind(n) not in TESTS for n in run.done), len(run.failed), over, run.graph())
    return look.scene.draw(width, rows, m, time.monotonic())


def panel(run, look, title, width, height=24, note=None):
    """The top of the screen, as lines.

    It has the same number of lines from start to end, with everything in the
    same place, so only the numbers and bars move.
    """
    knows = run.can_estimate()
    wide = min(width - 4, WIDEST)
    if look.scene and width >= 72 and height >= 24:
        art = scenery(run, look, title, width, max(9, min(13, height - 17)), note)
        return art + body(run, look, title, [[]], {0}, width, height - len(art), wide, run.steady_holder() if knows else None)
    left = run.steady_left() if knows else None
    holding = run.steady_holder() if knows else None
    share = run.progress(left)

    side = f"  {plural(run.threads, 'thread')}" if run.threads_told else ""
    lines = [[], [("  ", None), (f"{title:<{wide - len(side)}}", "bold"), (side, "dim")]]
    lines.append([("  ", None), *look.bar(share, max(wide - 6, 10)), (f" {int(share * 100):4d}%", "bold")])
    so_far = f"{clock(run.elapsed())} so far"
    if note or run.finished():
        when = [(note or "Finishing up", "bold")]
    elif not knows:
        when = [("Learning your run times" if run.planned else "Working out the time left", "bold")]
        if run.planned and wide >= 80:
            when.append(("   the next run will have a countdown", "dim"))
    else:
        when = [(f"{f'About {clock(left)} left' if left >= 1 else 'Almost done':<22}", "bold"),
                (f"done near {at(left)}", None)]
    used = sum(len(t) for t, _ in when)
    lines += [[("  ", None), *when, (f"{so_far:>{max(wide - used, len(so_far) + 2)}}", "dim")], []]
    return body(run, look, title, lines, {0, len(lines) - 1}, width, height, wide, holding)


def body(run, look, title, lines, gaps, width, height, wide, holding):
    """What is under the bar or the picture: counts, and what is running."""
    for label, kinds in GROUPS:
        nodes = run.of_kind(*kinds)
        if not nodes:
            continue
        done = sum(n in run.done for n in nodes)
        row = [(f"  {label:<10}", None), (f"{done:>4}", "bold"), (f" of {len(nodes):<5}", "dim")]
        room = wide - 21
        if len(nodes) * 2 <= room:
            row += [(look["cell" if n in run.done or n in run.running else "empty"] + " ",
                     look.hue(i / len(nodes)) if colour_of(run, n) == "good" else colour_of(run, n))
                    for i, n in enumerate(nodes)]
        else:
            row += look.bar(done / len(nodes), max(room, 5), "good", plain=True)
        lines.append(row)
    if not run.order:
        lines.append([(f"  {'Done':<10}", None), (f"{len(run.done):>4}", "bold"), (f" of {run.total}", "dim")])
        if title.startswith("dbt build"):  # keep the space models and tests are about to need
            lines.append([])
    lines += [[(f"  {'So far':<10} ", None), *so_far_line(run, look)], []]
    gaps.add(len(lines) - 1)

    # One row per thread, kept even while it is empty.
    seats = max(1, min(run.threads, MOST_SEATS, (height - len(lines) - 4) // 2))
    name_w = min(max((len(short(n)) for n in run.order if kind(n) not in TESTS), default=16), max(12, wide - 50))
    name_w = max(name_w, 16)
    bar_w = max(6, min(28, wide - name_w - 40))
    everyone = run.seated()
    going = [n for n in everyone if n]
    shown = everyone[:seats]
    if holding in going and holding not in shown:  # the one that matters is always on show
        shown = (shown[:-1] if len(shown) >= seats else shown) + [holding]
    lines.append([(f"  {look.word('Running now')}", "bold")] + [(f"   and {len(going) - sum(n is not None for n in shown)} more", "dim")]
                 * (len(going) > sum(n is not None for n in shown)))
    for i in range(seats):
        n = shown[i] if i < len(shown) else None
        lines.append(running_row(run, look, n, n == holding and len(going) > 1, name_w, bar_w) if n
                     else [(f"  {look['dot']}", "dim")])
    ahead = [n for n in run.order if n not in run.done and n not in run.running and kind(n) not in TESTS]
    more = f" and {len(ahead) - 3} more" if len(ahead) > 3 else ""
    lines.append([(f"  {look.word('Next')}  ", "dim"), (", ".join(short(n) for n in ahead[:3]) + more if ahead else "", "dim")]
                 if ahead else [])
    if len(lines) >= height:  # a tiny window: no spare lines, and the top matters most
        lines = [x for i, x in enumerate(lines) if i not in gaps][: max(height - 1, 1)]
    return [cut(line, width - 1) for line in lines]


WIDEST, MOST_SEATS = 100, 8
TESTS = ("test", "unit_test")


def so_far_line(run, look):
    rows, scanned = run.written()
    parts = [(f"{count(rows)} rows", None)] * bool(rows) + [(f"{size(scanned)} scanned", None)] * bool(scanned)
    parts += [(f"{len(run.failed)} failed", "bad")] * bool(run.failed)
    parts += [(plural(len(run.warned), "warning"), "warn")] * bool(run.warned)
    parts += [(f"{len(run.skipped)} skipped", "dim")] * bool(run.skipped)
    if not parts:
        return [("  no problems" if run.done else "  just started", "dim")]
    out = [("  ", None)]
    for i, part in enumerate(parts):
        out += [(f"  {look['dot']}  ", "dim")] * bool(i) + [part]
    return out


def finished_list(log, look, width, room, back, can_scroll):
    """The bottom of the screen: the last lines, or older ones when scrolled back."""
    if room < 3:
        return []
    fits, wide = room - 2, min(width - 4, WIDEST)
    back = max(0, min(back, len(log) - fits))
    end = len(log) - back
    first = max(0, end - fits)
    # Themes are a surprise, so nothing mentions them until someone has found one.
    side = f"t theme: {look.name}" if can_scroll and wide >= 60 and look.name != "basic" else ""
    if can_scroll and wide >= 60:
        side = f"d dbt's log   {side}".rstrip()
    if len(log) > fits:
        keys = f"{look['up']}{look['down']} scroll" if can_scroll else ""
        side = f"{first + 1} to {end} of {len(log)}   {f'{back} newer below' if back else keys}   {side}".rstrip()
    head = look.word("Finished")
    lines = [[], [(f"  {head}", "bold"), (f"{side:>{wide - len(head)}}", "warn" if back else "dim")]]
    return [cut(line, width - 1) for line in lines + [shorten(flat(x), width - 1) for x in log[first:end]]]


def shorten(line, width):
    """Where a line is too long, drop the words about last time before the number."""
    if sum(len(t) for t, _ in line) <= width:
        return line
    return [(t.replace(" since last time", "").replace("same as last time", "same"), s) for t, s in line]


def flat(line):
    """dbt's own messages can hold colour codes and tabs, which would upset the layout."""
    return [(re.sub(r"\x1b\[[0-9;]*m", "", t).expandtabs(4), s) for t, s in line]


def in_colour(text):
    """A line of dbt's log, with the colours dbt gave it as our own styles."""
    parts, style = re.split(r"\x1b\[([0-9;]*)m", text.expandtabs(4)), None
    out = [(parts[0], None)]
    for code, words in zip(parts[1::2], parts[2::2]):
        style = {"31": "bad", "32": "good", "33": "warn"}.get(code.split(";")[-1])
        out.append((words, style))
    return [(t, s) for t, s in out if t]


def wrap(line, width):
    """A long line over as many rows as it needs, lined up after the time. The end
    of an error is often the part that matters, so nothing is cut."""
    rows, row, room = [], [], width
    indent = " " * 10 if width >= 40 else ""
    for text, style in line:
        while text:
            if not room:
                rows.append(row)
                row, room = [(indent, None)], width - len(indent)
            row.append((text[:room], style))
            text, room = text[room:], max(0, room - len(text))
    return rows + [row]


def dbt_log(run, look, title, log, width, height, back, note=None):
    """The whole window as plain dbt would have it, under one line with the time left."""
    if note or run.finished():
        when = note or "Finishing up"
    elif run.can_estimate():
        when = f"about {clock(run.steady_left())} left"
    else:
        when = f"{clock(run.elapsed())} so far"
    return page(look, title, f"{when}   {len(run.done)} of {run.total}", log, "d to go back", width,
                 height, back)


def page(look, title, about, log, keys, width, height, back):
    """A list that fills the window, under one line that says what it is."""
    fits = max(1, height - 2)
    back = max(0, min(back, len(log) - fits))
    end = len(log) - back
    if len(log) > fits:
        keys = (f"{back} newer below   " if back else f"{look['up']}{look['down']} scroll   ") + keys
    head = [(f"  {title}", "bold"), (f"   {about}", None)]
    room = width - 1 - sum(len(t) for t, _ in head)
    if room >= len(keys) + 2:
        head.append((f"{keys:>{room}}", "warn" if back else "dim"))
    return [cut(line, width - 1) for line in [head, []] + [shorten(flat(x), width - 1) for x in log[max(0, end - fits):end]]]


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
    wide = max((len(short(n)) for n in run.order if kind(n) not in TESTS), default=0)
    name = f"{short(node):<{min(wide, 48)}}"
    if node in run.failed:
        bad = run.facts.get(node, {}).get("failures")
        why = f"failed on {plural(bad, 'row')}" if bad and kind(node) == "test" else "failed"
        return [(f"  {look['no']} {name}  {why}", "bad")]
    if node in run.skipped and kind(node) in TESTS:
        return None  # the model it tests says enough
    if node in run.skipped:
        return [(f"  {look['skip']} {name}  skipped", "dim")]
    if kind(node) in TESTS:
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
    elif before is not None:
        out.append(("   same as last time", "dim"))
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
        lines.append([(f"  {fit(short(n), name_w):<{name_w}}  ", None), (look.road(0, first, True), "track"),
                      (look["bar"] * size, "accent" if n in chain else "good"),
                      (look.road(0, bar_w - first - size, True), "track"),
                      (f" {took((times or {}).get(n, b - a)):>7}", "dim")])
    if len(spans) > len(rows):
        lines.append([(f"  The {len(rows)} longest of {len(spans)}.", "dim")])
    return [cut(line, width - 1) for line in lines]


def ending(run, look, width):
    """The theme's last picture, kept in the terminal."""
    if not look.scene or width < 72 or run.stopped or not run.finished():
        return []
    return [[], *scenery(run, look, "", min(width - 1, 100), 9, over=True)]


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
    # Last, so it is right above the prompt when the run ends.
    verdict = [*ending(run, look, width), [], [*head, *[(dot + c, "dim") for c in counts]]]
    if run.failed and not run.stopped:
        verdict.append([("  Once it is fixed, ", None), ("dbt retry", "accent"), (" picks up from here.", None)])
    look_at, odd = [], run.odd()
    if odd:
        look_at += [[], [("  Worth a look", "bold")]]
        look_at += [[("  ", None), (short(n), "warn"), (f" {why}.", None)] for n, why in odd[:8]]
        if len(odd) > 8:
            look_at.append([(f"  and {len(odd) - 8} more", "dim")])
    missing = run.no_rows()
    if missing and not run.stopped:
        look_at += [[], [(f"  No row counts: {missing}", "dim")]]
    lines, end = [], look_at + verdict
    if len(run.actual) < 2 or run.failed or run.stopped or not run.finished():
        return [cut(line, width - 1) for line in end] + [[]]
    parents = {n: run.parents.get(n, set()) & run.actual.keys() for n in run.actual}
    _, chain = simulate(run.actual, parents, run.threads)
    lines += [[], [("  Timeline", "bold"), ("   the run's length comes from the ", "dim"), (look.theme["orange"], "accent"),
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
    return [cut(line, width - 1) for line in lines + end] + [[]]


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
    """The terminal.

    While models run, it borrows the whole window the way an editor does, so
    nothing scrolls away under you. When the run ends it hands the window back
    and prints the full list there, to keep. In a CI log it prints a line every
    30 seconds instead.
    """

    def __init__(self, out=None, live=None, theme=None):
        self.out = out or sys.stdout
        if hasattr(self.out, "reconfigure"):
            self.out.reconfigure(errors="replace")
        self.live = (self.out.isatty() and os.environ.get("TERM") != "dumb") if live is None else live
        if self.live and os.name == "nt":
            os.system("")  # turns on colour codes in older Windows consoles
        self.look, self.keys = Look(self.out, theme or themes.current()), Keys()
        self.last, self.title, self.waiting = 0.0, None, False
        self.spaced, self.shown = False, set()
        self.full, self.log, self.back, self.drawn, self.drawn_size = False, [], 0, [], None
        self.old_pause, self.room = None, 10
        self.ours, self.dbt, self.plain = [], [], False  # what dbt itself said, and whether that is on show
        self.rows, self.rows_for = [], (0, 0)  # the same, wrapped: how many lines so far, and to what width

    def size(self):
        return shutil.get_terminal_size((100, 24))

    def write(self, text):
        self.out.write(text)
        self.out.flush()

    def line(self, line):
        if self.full:
            self.log.append(line)
            self.back += bool(self.back and not self.plain)  # stay on what you scrolled back to read
        else:
            self._clear_wait()
            self.write(self.look.paint(line) + "\n")

    def heard(self, stamp, message):
        """Keep dbt's own line, for when someone asks to see its log."""
        for part in str(message).splitlines() or [""]:
            self.dbt.append(f"{stamp}  {part}" if stamp else part)
        if self.back and self.plain:  # stay on what you scrolled back to read
            before = len(self.rows)
            self.back += len(self.dbt_rows()) - before

    def dbt_rows(self):
        """dbt's log wrapped to the window. Only new lines are worked on, which keeps huge projects cheap."""
        width = max(1, self.size()[0] - 1)
        if self.rows_for[1] != width:
            self.rows, self.rows_for = [], (0, width)
        for text in self.dbt[self.rows_for[0]:]:
            self.rows += wrap(in_colour(text), width)
        self.rows_for = (len(self.dbt), width)
        return self.rows

    def text(self, text):
        self.line([(text, None)])

    def wait(self, message):
        """A spinner on one line, before there is anything to show."""
        now = time.monotonic()
        if self.live and not self.full and now - self.last >= 0.1:
            self.last, self.waiting = now, True
            self.look.tick += 1
            row = [("  ", None), (self.look.spin(), "accent"), (f" {message}", "dim")]
            self.write("\x1b[?25l\r" + self.look.paint(cut(row, self.size().columns - 1)) + "\x1b[K")

    def _clear_wait(self):
        if self.waiting:
            self.waiting = False
            self.write("\r\x1b[K\x1b[?25h")

    def open(self):
        """Take the window: 1049 is a second screen, 1007 sends the wheel as arrow
        keys, and 7 off stops long lines from wrapping."""
        self._clear_wait()
        self.full, self.drawn = True, []
        self.keys.start()
        if hasattr(signal, "SIGTSTP") and threading.current_thread() is threading.main_thread():
            self.old_pause = signal.signal(signal.SIGTSTP, self.pause)
        self.write("\x1b[?1049h\x1b[?1007h\x1b[?7l\x1b[?25l\x1b[2J")

    def leave(self):
        """Give the window back as it was."""
        if self.full:
            self.full = False
            self.keys.stop()
            if self.old_pause is not None:
                signal.signal(signal.SIGTSTP, self.old_pause)
                self.old_pause = None
            self.write("\x1b[?7h\x1b[?1007l\x1b[?1049l\x1b[?25h")

    def pace(self):
        """Seconds between frames: smooth for a scene, lighter over SSH, calm without one."""
        return 0.1 if not self.look.scene else 0.2 if "SSH_CONNECTION" in os.environ else 1 / 15

    def pause(self, _number, _frame):
        """Ctrl+Z: hand the window back, sleep, and take it again after fg."""
        self.leave()
        os.kill(os.getpid(), signal.SIGSTOP)
        self.open()

    def draw(self, run, title, note=None):
        now = time.monotonic()
        if not self.live:
            if now - (self.last or run.started_at) >= 30:
                self.last = now
                self.text(one_line(run))
            return
        if not self.full:
            self.open()
        columns, rows = self.size()
        moved = self.scroll(self.keys.read(), self.room)  # first, since it may change the theme
        if not moved and now - self.last < self.pace() and self.drawn:
            return
        top = [] if self.plain else panel(run, self.look, title, columns, rows, note)[: rows - 1]
        self.room = rows - len(top) - 2
        self.scroll([], self.room)
        self.last = now
        self.look.tick += 1
        if self.plain:
            lines = dbt_log(run, self.look, title, self.dbt_rows(), columns, rows, self.back, note)
        else:
            lines = top + finished_list(self.log, self.look, columns, rows - len(top), self.back, self.keys.on)
        self.show(lines, (columns, rows))
        self.name_tab(f"{int(run.furthest * 100)}% {title}" if not run.can_estimate()
                      else f"{clock(run.steady_left())} left, {title}")

    def scroll(self, moves, fits):
        most, was = max(0, len(self.dbt_rows() if self.plain else self.log) - fits), self.back
        for move in moves:
            if move == "log":
                self.plain, self.back = not self.plain, 0
                return True  # the two lists differ in length, so any other key waits for the next frame
            if move == "quit":
                continue  # only means something once the run is over
            if move == "theme":
                self.look.wear(themes.after(self.look.name))
                try:
                    themes.save(self.look.name)  # the next run looks the same
                except OSError:
                    pass
                was = None  # draw it now
                continue
            step = {"up": 1, "down": -1, "page up": fits - 1, "page down": 1 - fits, "top": most, "bottom": -most}
            self.back = max(0, min(self.back + step[move], most))
        self.back = min(self.back, most)
        return self.back != was

    def show(self, lines, size):
        """Write only the lines that changed, so a still screen is truly still."""
        if self.look.back:  # the theme's background fills the window
            lines = lines + [[]] * (size[1] - len(lines))
        painted = [self.look.paint(line, size[0]) for line in lines]
        out = ""
        if size != self.drawn_size:
            self.drawn, self.drawn_size, out = [], size, "\x1b[2J"
        for i in range(max(len(painted), len(self.drawn))):
            new = painted[i] if i < len(painted) else ""
            if i >= len(self.drawn) or new != self.drawn[i]:
                out += f"\x1b[{i + 1};1H{new}\x1b[K"
        self.drawn = painted
        if out:
            self.write("\x1b[?2026h" + out + "\x1b[?2026l")

    def name_tab(self, name):
        """The countdown in the tab's title, for when you are in another one."""
        if name != self.title:
            # 22 and 23 save the title the tab had and put it back
            self.write(("" if self.title else "\x1b[22;2t") + f"\x1b]2;{name}\x07")
            self.title = name

    def finish(self):
        """Back to the normal screen, with everything that was listed."""
        self._clear_wait()
        if self.full:
            self.leave()
            # Whichever list was on show is the one to keep.
            kept = [in_colour(x) for x in self.dbt] if self.plain else self.log
            self.write("".join(self.look.paint(x) + "\n" for x in kept))
            self.ours, self.log = self.log, []

    def linger(self, title, ending, seconds=10):
        """After a run, a moment to press d and swap between our view and dbt's.

        It ends by itself, so a command waiting its turn after this one still
        gets it. Once d is pressed it stays until closed.
        """
        if not self.live or not self.dbt:
            return
        self.close()  # the tab gets its own name back now, not after the wait
        ours, other = self.ours + ending, "dbt-eta's view" if self.plain else "dbt's log"
        self.keys.start()
        if not self.keys.on:
            return
        try:
            self.write(self.look.paint([("  d", "accent"), (f" to swap to {other}, any other key to finish", "dim")]))
            end, asked = time.monotonic() + seconds, False
            while time.monotonic() < end and not asked:
                asked = "log" in self.keys.read()
                if self.keys.pressed and not asked:
                    break
                time.sleep(0.03)
            self.write("\r\x1b[K")
            if asked:
                self.keys.stop()
                self.browse(title, ours)
        except KeyboardInterrupt:  # the run is over, so this only means "done here"
            self.write("\r\x1b[K")
        finally:
            self.leave()
            self.keys.stop()

    def browse(self, title, ours):
        """Both views of a finished run, d to swap and q to close."""
        self.plain, self.back = not self.plain, 0  # start with the one that is not in the terminal
        self.open()
        while self.keys.on:
            columns, rows = self.size()
            log, fits = self.dbt_rows() if self.plain else ours, max(1, rows - 2)
            about = "as plain dbt" if self.plain else "with dbt-eta"
            keys = f"d {'dbt-eta' if self.plain else 'plain dbt'}   q close"
            self.show(page(self.look, title, about, log, keys, columns, rows, self.back), (columns, rows))
            most = max(0, len(log) - fits)
            for move in self.keys.read():
                if move == "quit":
                    return
                if move == "log":
                    self.plain, self.back = not self.plain, 0
                    break
                step = {"up": 1, "down": -1, "page up": fits - 1, "page down": 1 - fits, "top": most, "bottom": -most}
                self.back = max(0, min(self.back + step.get(move, 0), most))
            time.sleep(0.03)

    def close(self):
        self.finish()
        if self.title:
            self.write("\x1b[23;2t")
            self.title = None
