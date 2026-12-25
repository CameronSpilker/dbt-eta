"""The graph and the clock: pure functions, no dbt and no files."""
import heapq


def selected_parents(selected, parent_map):
    """Each selected node's nearest selected ancestors.

    dbt keeps the order between two selected nodes even when the nodes between
    them are ephemeral or were not selected, so those are walked through.
    """
    selected = set(selected)
    out = {}
    for node in selected:
        found, seen, stack = set(), set(), list(parent_map.get(node, ()))
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            if p in selected:
                found.add(p)
            else:
                stack.extend(parent_map.get(p, ()))
        out[node] = found
    return out


def topo(parents):
    left = {n: len(ps) for n, ps in parents.items()}
    kids = children(parents)
    ready = [n for n, c in left.items() if c == 0]
    order = []
    while ready:
        n = ready.pop()
        order.append(n)
        for k in kids[n]:
            left[k] -= 1
            if left[k] == 0:
                ready.append(k)
    return order


def children(parents):
    kids = {n: set() for n in parents}
    for n, ps in parents.items():
        for p in ps:
            kids[p].add(n)
    return kids


def add_test_edges(parents, is_test):
    """In `dbt build`, a model waits for the tests on everything above it."""
    above = {}
    for n in topo(parents):
        above[n] = set(parents[n]).union(*(above[p] for p in parents[n]))
    kids = children(parents)
    out = {n: set(ps) for n, ps in parents.items()}
    for t in parents:
        if not is_test(t) or not parents[t]:
            continue
        for c in set().union(*(kids[p] for p in parents[t])):
            if not is_test(c) and parents[t] <= above[c]:
                out[c].add(t)
    return out


def priorities(parents):
    """How many nodes sit below each one. dbt starts the busiest first."""
    kids, below = children(parents), {}
    for n in reversed(topo(parents)):
        below[n] = set(kids[n]).union(*(below[k] for k in kids[n]))
    return {n: len(b) for n, b in below.items()}


def simulate(remaining, parents, threads, running=(), priority=None):
    """Seconds until a run ends, and the chain of nodes that decides it."""
    return play_out(remaining, parents, threads, running, priority)[:2]


def play_out(remaining, parents, threads, running=(), priority=None):
    """Play out the rest of a run.

    `remaining` maps each unfinished node to its seconds left. Returns the
    seconds until the last one ends, the chain of nodes that decides it (first
    to last), and when each node starts and ends.
    """
    if not remaining:
        return 0.0, [], {}
    priority = priority or {}
    waiting = {n: sum(p in remaining for p in parents.get(n, ())) for n in remaining}
    kids = {n: [] for n in remaining}
    for n in remaining:
        for p in parents.get(n, ()):
            if p in kids:
                kids[p].append(n)

    running = [n for n in running if n in remaining]
    threads = max(threads, len(running), 1)
    active, held_by, ready, spans = [], {}, [], {}
    for n in running:
        heapq.heappush(active, (remaining[n], n))
        held_by[n] = None
        spans[n] = (0.0, remaining[n])
    for n, count in waiting.items():
        if count == 0 and n not in held_by:
            heapq.heappush(ready, (-priority.get(n, 0), n))

    now, last = 0.0, None
    while ready or active:
        while ready and len(active) < threads:
            _, n = heapq.heappop(ready)
            held_by[n] = last
            spans[n] = (now, now + remaining[n])
            heapq.heappush(active, (now + remaining[n], n))
        now, last = heapq.heappop(active)
        for k in kids[last]:
            waiting[k] -= 1
            if waiting[k] == 0:
                heapq.heappush(ready, (-priority.get(k, 0), k))

    chain, n = [], last
    while n is not None:
        chain.append(n)
        n = held_by[n]
    return now, chain[::-1], spans


def best_speedups(durations, parents, threads, top=3, consider=25):
    """Seconds the whole run would lose if one node took half as long."""
    priority = priorities(parents)
    base, _ = simulate(durations, parents, threads, priority=priority)
    slowest = sorted(durations, key=durations.get, reverse=True)[:consider]
    saved = []
    for n in slowest:
        total, _ = simulate({**durations, n: durations[n] / 2}, parents, threads, priority=priority)
        saved.append((base - total, n))
    return [(s, n) for s, n in sorted(saved, reverse=True)[:top] if s > max(0.5, base * 0.02)]
