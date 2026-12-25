"""One run: what is planned, going and done, and how long is left."""
import time

from .history import GOOD, kind
from .schedule import play_out, priorities


class Run:
    def __init__(self, parents, estimates, guessed, threads=None, clock=time.monotonic):
        self.parents, self.estimates, self.guessed = parents, estimates, guessed
        self.priority = priorities(parents)
        self.threads, self.clock = threads or 1, clock
        self.started_at, self.total = clock(), len(parents)
        self.running, self.done, self.actual = {}, set(), {}
        self.failed, self.skipped, self.spans = set(), set(), {}
        self.begun, self.first_guess, self.furthest = False, None, 0.0
        self._left, self.stopped = None, False
        self.order = sorted(parents, key=self._planned_start())

    def _planned_start(self):
        spans = play_out(self.estimates, self.parents, self.threads, priority=self.priority)[2]
        return lambda n: (spans[n][0], -self.priority[n], n)

    def handle(self, event):
        name, data = event.get("info", {}).get("name", ""), event.get("data") or {}
        node_info = data.get("node_info") or {}
        node = node_info.get("unique_id")
        if name == "ConcurrencyLine":
            self.threads = data.get("num_threads") or self.threads
            self.total = data.get("node_count") or self.total
            self.started_at, self.begun = self.clock(), True
            self.order.sort(key=self._planned_start())
            if self.can_estimate():
                self.first_guess = self.left()[0]
        elif not node or "Batch" in name:
            return
        elif name == "LogStartLine":
            self.running[node] = self.clock()
        elif "execution_time" in data or "Skip" in name:
            began = self.running.pop(node, None)
            self.done.add(node)
            status = node_info.get("node_status")
            if "Skip" in name or status == "skipped":
                self.skipped.add(node)
                return
            if began is not None:
                self.spans[node] = (began - self.started_at, self.clock() - self.started_at)
            if status in GOOD:
                self.actual[node] = data["execution_time"]
            if status not in GOOD or status == "fail":
                self.failed.add(node)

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
