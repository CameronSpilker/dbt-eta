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

    run = Run(parents, usual, set(), threads)
    run.handle({"info": {"name": "ConcurrencyLine"}, "data": {"num_threads": threads, "node_count": len(parents)}})
    screen.text("  A made up project, to show how dbt-eta looks. Nothing is really running.\n")
    for moment, starts, node in script:
        while run.elapsed() < moment:
            screen.draw(run, "dbt build")
            time.sleep(0.02)
        info = {"unique_id": node, "node_status": "started" if starts else "success"}
        data = {"node_info": info} if starts else {"node_info": info, "execution_time": really[node]}
        run.handle({"info": {"name": "LogStartLine" if starts else "LogModelResult"}, "data": data})
        line = None if starts else result_line(run, screen.look, node)
        if line:
            screen.line(line)
    screen.flush()
    for line in summary(run, screen.look, screen.size().columns):
        screen.line(line)
