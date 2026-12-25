"""Past run times, kept on this machine only."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from statistics import median

KEEP = 5


def cache_path(project_dir, target):
    root = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    key = hashlib.sha256(f"{Path(project_dir).resolve()}|{target or ''}".encode()).hexdigest()[:16]
    return Path(root) / "dbt-eta" / f"{key}.json"


class History:
    """Full refreshes are timed apart, since they can be far slower."""

    def __init__(self, path, full_refresh=False):
        self.path, self.mode = Path(path), "full" if full_refresh else "normal"
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        self.times = data.get("times", {})
        self.threads = data.get("threads")
        self.rows = data.get("rows", {})  # how many each table had last time

    def key(self, node):
        return f"{self.mode}:{node}"

    def add(self, node, seconds):
        self.times[self.key(node)] = (self.times.get(self.key(node), []) + [round(seconds, 3)])[-KEEP:]

    def seed(self, run_results):
        """Learn from dbt's own last run when there is nothing better."""
        was_full = bool(run_results.get("args", {}).get("full_refresh"))
        if was_full != (self.mode == "full"):
            return
        results = run_results.get("results", [])
        workers = {r.get("thread_id") for r in results} - {None}
        self.threads = self.threads or len(workers) or None
        for r in results:
            node = r.get("unique_id")
            if node and self.key(node) not in self.times and r.get("status") in GOOD:
                self.add(node, r.get("execution_time") or 0)

    def estimate(self, nodes):
        """Seconds per node, and the nodes that had to be guessed."""
        known = {n: median(self.times[self.key(n)]) for n in nodes if self.times.get(self.key(n))}
        by_kind = {}
        for n, s in known.items():
            by_kind.setdefault(kind(n), []).append(s)
        guessed = {n for n in nodes if n not in known}
        for n in guessed:
            same = by_kind.get(kind(n)) or list(known.values())
            known[n] = median(same) if same else 0.0
        return known, guessed

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent)
        with os.fdopen(fd, "w") as f:
            json.dump({"times": self.times, "threads": self.threads, "rows": self.rows}, f)
        os.replace(tmp, self.path)


GOOD = {"success", "pass", "warn", "fail"}


def kind(node):
    return node.split(".", 1)[0]
