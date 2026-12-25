"""A made up run, so anyone can see dbt-eta without a dbt project."""
import random
import time

from .display import result_line, summary
from .run import Run
from .schedule import add_test_edges, play_out, priorities

MODELS = {
    "stg_customers": (1.6, []), "stg_orders": (2.4, []), "stg_payments": (1.9, []), "stg_products": (1.1, []),
    "stg_sessions": (3.2, []), "stg_events": (4.1, []), "stg_refunds": (0.9, []), "stg_campaigns": (0.8, []),
    "int_orders_paid": (2.2, ["stg_orders", "stg_payments"]), "int_refunds": (1.0, ["stg_refunds", "stg_orders"]),
    "int_sessions": (6.5, ["stg_sessions", "stg_events"]), "int_touches": (2.0, ["int_sessions", "stg_campaigns"]),
    "dim_customers": (1.7, ["stg_customers", "int_orders_paid"]), "dim_products": (0.9, ["stg_products"]),
    "fct_orders": (2.8, ["int_orders_paid", "int_refunds"]), "fct_sessions": (3.4, ["int_sessions"]),
    "fct_attribution": (2.6, ["int_touches", "fct_orders"]), "rpt_revenue": (1.2, ["fct_orders", "dim_customers"]),
    "rpt_funnel": (1.5, ["fct_sessions", "fct_attribution"]), "rpt_products": (0.8, ["dim_products", "fct_orders"]),
}
# Rows now and last time. Models not here are views, which hold no rows.
ROWS = {
    "stg_customers": (91_204, 90_811), "stg_orders": (482_310, 480_122), "stg_payments": (513_770, 511_406),
    "stg_products": (1_204, 1_204), "stg_sessions": (2_500_000, 2_487_300), "stg_events": (18_400_000, 18_310_000),
    "stg_refunds": (2_310, 9_870), "int_orders_paid": (468_020, 465_900), "int_sessions": (2_498_112, 2_485_020),
    "int_touches": (3_120_400, 3_104_100), "dim_customers": (91_204, 90_811), "dim_products": (1_204, 1_204),
    "fct_orders": (482_310, 480_122), "fct_sessions": (12_700, None), "fct_attribution": (468_020, 465_900),
    "rpt_revenue": (1_096, 1_095),
}


def result(node, seconds):
    """What dbt would say when this node ends."""
    model = node.split(".")[2]
    how = "test" if node.startswith("test") else "incremental" if model == "fct_sessions" else \
        "table" if model in ROWS else "view"
    said = {"rows_affected": ROWS[model][0]} if model in ROWS else {}
    if how == "incremental":
        said.update(rows_inserted=12_040, rows_updated=660)
    info = {"unique_id": node, "node_status": "success", "materialized": how}
    yield {"info": {"name": "LogModelResult"}, "data": {"node_info": info, "execution_time": seconds}}
    yield {"info": {"name": "NodeFinished"}, "data": {"node_info": info, "run_result": {"adapter_response": said}}}


def dbt_line(node, number, total, seconds=None):
    """A line the way dbt prints it."""
    name, test = node.split(".")[2], node.startswith("test")
    what = f"test {name}" if test else f"sql {'table' if name in ROWS else 'view'} model shop.{name}"
    if seconds is None:
        said, end = f"START {what}", "[RUN]"
    else:
        said = f"PASS {name}" if test else f"OK created {what}"
        end = f"[\x1b[32m{'PASS' if test else 'SUCCESS'}\x1b[0m in {seconds:.2f}s]"
    return f"{f'{number} of {total} {said} ':.<80} {end}"


def play(screen, threads=4):
    parents = {f"model.shop.{m}": {f"model.shop.{p}" for p in ps} for m, (_, ps) in MODELS.items()}
    usual = {f"model.shop.{m}": s for m, (s, _) in MODELS.items()}
    for m in MODELS:
        for check in ("unique", "not_null"):
            parents[f"test.shop.{check}_{m}_id.x"] = {f"model.shop.{m}"}
            usual[f"test.shop.{check}_{m}_id.x"] = 0.15
    parents = add_test_edges(parents, lambda n: n.startswith("test"))
    dice = random.Random(4)
    really = {n: s * dice.uniform(0.85, 1.25) for n, s in usual.items()}
    spans = play_out(really, parents, threads, priority=priorities(parents))[2]
    script = sorted([(a, 1, n) for n, (a, _) in spans.items()] + [(b, 0, n) for n, (_, b) in spans.items()])

    before = {f"model.shop.{m}": was for m, (_, was) in ROWS.items() if was}
    run = Run(parents, usual, set(), threads, rows_before=before)
    run.handle({"info": {"name": "ConcurrencyLine"}, "data": {"num_threads": threads, "node_count": len(parents)}})
    screen.text("  A made up project, to show how dbt-eta looks. Nothing is really running.\n")
    order, stamp = {}, lambda: time.strftime("%H:%M:%S", time.gmtime())  # dbt's log is in UTC too
    screen.heard(stamp(), f"Concurrency: {threads} threads (target='dev')")
    screen.heard(stamp(), "")
    for moment, starts, node in script:
        while run.elapsed() < moment:
            screen.draw(run, "dbt build")
            time.sleep(0.02)
        if starts:
            run.handle({"info": {"name": "LogStartLine"}, "data": {"node_info": {"unique_id": node}}})
            order[node] = len(order) + 1
            screen.heard(stamp(), dbt_line(node, order[node], len(parents)))
        else:
            for event in result(node, really[node]):
                run.handle(event)
            screen.heard(stamp(), dbt_line(node, order[node], len(parents), really[node]))
        line = None if starts else result_line(run, screen.look, node)
        if line:
            screen.line(line)
    end = time.monotonic() + 1.5  # dbt takes about this long to say goodbye
    while screen.live and time.monotonic() < end:
        screen.draw(run, "dbt build")
        time.sleep(0.02)
    screen.finish()
    ending = summary(run, screen.look, screen.size().columns)
    for line in ending:
        screen.line(line)
    screen.linger("dbt build", ending)


def moment(look):
    """A run half way through, to show what a theme looks like."""
    from .scenes import Moment
    order = list(MODELS)
    graph = {"order": order, "key": 1, "parents": {m: MODELS[m][1] for m in order},
             "state": lambda n: "done" if order.index(n) < 11 else "run" if order.index(n) < 14 else "wait"}
    return Moment(0.55, "9s", f"{look.name}   {look.theme['about']}", "", ("left", ""), [(0, 0.7), (1, 0.3), (2, 0.9)],
                  done=11, graph=graph)
