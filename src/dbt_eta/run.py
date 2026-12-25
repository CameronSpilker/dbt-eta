"""One run: what is planned, going and done, and how long is left."""
import time

from . import facts
from .history import GOOD, kind
from .schedule import play_out, priorities


class Run:
    def __init__(self, parents, estimates, guessed, threads=None, clock=time.monotonic, rows_before=None):
        self.threads, self.clock = threads or 1, clock
        self.started_at, self.total = clock(), len(parents)
        self.facts, self.rows_before = {}, rows_before or {}
        self.running, self.done, self.actual = {}, set(), {}
        self.failed, self.skipped, self.warned, self.spans = set(), set(), set(), {}
        self.begun, self.first_guess, self.furthest = False, None, 0.0
        self._left, self.stopped, self.threads_told = None, False, False
        self.seats, self._ends, self._holder, self._rival = [], None, None, None
        self._graph = None
        self.planned, self.adapter = False, ("", "")
        self.plan(parents, estimates, guessed)

    def plan(self, parents, estimates, guessed):
        """The plan can arrive after dbt has started, so nobody waits for it."""
        self.parents, self.estimates, self.guessed = parents, estimates, guessed
        self.priority, self._left = priorities(parents), None
        self.total = self.total if self.begun else len(parents)
        self.planned = bool(parents)
        self.order = sorted(parents, key=self._planned_start())
        if self.begun and self.can_estimate():
            self.first_guess = self.elapsed() + self.left()[0]

    def _planned_start(self):
        spans = play_out(self.estimates, self.parents, self.threads, priority=self.priority)[2]
        return lambda n: (spans[n][0], -self.priority[n], n)

    def handle(self, event):
        name, data = event.get("info", {}).get("name", ""), event.get("data") or {}
        node_info = data.get("node_info") or {}
        node = node_info.get("unique_id")
        if name == "ConcurrencyLine":
            self.threads = data.get("num_threads") or self.threads
            self.threads_told = True
            self.total = data.get("node_count") or self.total
        elif name == "AdapterRegistered":
            self.adapter = (data.get("adapter_name") or "", str(data.get("adapter_version") or "").lstrip("="))
        elif not node or "Batch" in name:
            return
        elif name == "LogStartLine":
            if not self.begun:  # signing in to the warehouse comes before this, and is not counted
                self._begin(data.get("total"))
            self.running[node] = self.clock()
            self.threads = max(self.threads, len(self.running))
            if kind(node) not in ("test", "unit_test"):
                self._seat(node)
        elif name == "NodeFinished":
            self.facts[node] = facts.read(data)
        elif "execution_time" in data or "Skip" in name:
            began = self.running.pop(node, None)
            if node in self.seats:
                self.seats[self.seats.index(node)] = None
            self.done.add(node)
            status = node_info.get("node_status")
            if "Skip" in name or status == "skipped":
                self.skipped.add(node)
                return
            if began is not None:
                self.spans[node] = (began - self.started_at, self.clock() - self.started_at)
            if status in GOOD:
                self.actual[node] = data["execution_time"]
            if status == "warn":
                self.warned.add(node)
            if status not in GOOD or status == "fail":
                self.failed.add(node)

    def graph(self):
        """The models and what each is built from, for drawing."""
        if self._graph is None or self._graph["key"] != (id(self.parents), self.begun):
            order = [n for n in self.order if kind(n) not in ("test", "unit_test")]
            if len(order) > 60:  # too many to draw, so the ones that matter most to the run's length
                order.sort(key=lambda n: -self.priority.get(n, 0))
            inside = set(order)
            self._graph = {"order": order, "key": (id(self.parents), self.begun), "state": self.state,
                           "parents": {n: sorted(self.parents[n] & inside) for n in order}}
        return self._graph if self.order else None

    def state(self, node):
        return ("bad" if node in self.failed else "skip" if node in self.skipped else "done" if node in self.done
                else "run" if node in self.running else "wait")

    def seated(self):
        """What to list as running. Most tests end at once and would only
        flicker, so a test gets a row after two seconds."""
        for node, began in self.running.items():
            if node not in self.seats and self.clock() - began >= 2:
                self._seat(node)
        return self.seats

    def _seat(self, node):
        """A running node keeps its row until it ends, so rows never trade places."""
        if None in self.seats:
            self.seats[self.seats.index(None)] = node
        else:
            self.seats.append(node)

    def _begin(self, total):
        self.total = total or self.total
        self.started_at, self.begun = self.clock(), True
        self.order.sort(key=self._planned_start())
        if self.can_estimate():
            self.first_guess = self.left()[0]

    def written(self):
        """Rows and bytes so far, over every node that reported them."""
        return (sum(f.get("rows", 0) for f in self.facts.values()),
                sum(f.get("bytes", 0) for f in self.facts.values()))

    def no_rows(self):
        """Why no table came with a row count, or None when one did."""
        tables = [f for n, f in self.facts.items() if n in self.actual and f.get("how") == "table"]
        if tables and not any("rows" in f for f in tables):
            return facts.why_no_rows(*self.adapter)
        return None

    def odd(self):
        """Tables worth a look, as (node, what is odd)."""
        found = ((n, facts.worth_a_look(f, self.rows_before.get(n))) for n, f in self.facts.items()
                 if n in self.actual)
        return [(n, why) for n, why in found if why]

    def elapsed(self):
        return self.clock() - self.started_at

    def finished(self):
        return self.begun and len(self.done) >= self.total

    def of_kind(self, *kinds):
        return [n for n in self.order if kind(n) in kinds]

    def can_estimate(self):
        """Only when most of the work left has been timed before."""
        left = [n for n in self.parents if n not in self.done]
        return bool(self.parents) and sum(n in self.guessed for n in left) * 2 <= len(left)

    def pace(self):
        """How this run compares with the past, slow to react on purpose."""
        timed = [n for n in self.actual if n in self.estimates and n not in self.guessed]
        was = sum(self.estimates[n] for n in timed)
        damp = 0.25 * sum(self.estimates.values()) or 1.0
        ratio = (sum(self.actual[n] for n in timed) + damp) / (was + damp)
        return min(max(ratio, 0.5), 3.0)

    def left(self):
        """Seconds to go, and the running node everything is waiting on.

        Worked out at most twice a second, which keeps huge projects cheap.
        """
        now, state = self.clock(), (len(self.done), len(self.running))
        if self._left is None or self._left[0] != state or now - self._left[1] >= 0.5:
            self._left = (state, now, self._work_out())
        return self._left[2]

    def steady_left(self):
        """The time left, made calm to look at.

        It counts down like a clock, and moves only when the estimate has
        really changed.
        """
        now, left = self.clock(), self.left()[0]
        shown = None if self._ends is None else self._ends - now
        if shown is None or shown < 0 or abs(shown - left) > max(1.5, left * 0.08):
            self._ends = now + left
        return self._ends - now

    def steady_holder(self):
        """What is holding up the run. A new one has to last a second to count,
        so the label does not hop between two that are nearly equal."""
        now, holding = self.clock(), self.left()[1]
        if holding == self._holder or self._holder not in self.running:
            self._holder, self._rival = holding, None
        elif not self._rival or self._rival[0] != holding:
            self._rival = (holding, now)
        elif now - self._rival[1] >= 1:
            self._holder, self._rival = holding, None
        return self._holder

    def _work_out(self):
        now, pace, remaining = self.clock(), self.pace(), {}
        for n in self.parents:
            if n in self.done:
                continue
            est = self.estimates[n] * pace
            if n in self.running:
                spent = now - self.running[n]
                # Past its usual time: allow it a little more, growing with it.
                est = max(est - spent, 0.1 * spent)
            remaining[n] = est
        seconds, chain, _ = play_out(remaining, self.parents, self.threads, self.running, self.priority)
        return seconds, next((n for n in chain if n in self.running), None)

    def progress(self, left=None):
        """0 to 1, by time when it is known and by count when not. Never goes back."""
        if self.finished():
            return 1.0
        if left is None:
            now = len(self.done) / max(self.total, 1)
        else:
            now = self.elapsed() / max(self.elapsed() + left, 0.001)
        self.furthest = max(self.furthest, min(now, 0.99))
        return self.furthest
