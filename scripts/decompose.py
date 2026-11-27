"""Decomposition lower bounds: min of a sum >= sum of mins.

A window's cut is the sum, over any split of its transactions into disjoint
groups, of each group's cut under one shared partition. So

    OPT(window) >= sum over groups g of OPT(window restricted to g's edges)

where each restricted problem keeps every vertex weight (the balance is the
whole window's) but only g's hyperedges. Dropping hyperedges is a relaxation,
and the best bound CP-SAT proves for each group is a valid lower bound on
that group's minimum, so the sum is a valid lower bound on the window.

Groups here are the window's slots (any number of them). Compared against the direct bound from
cpsat.py on the same windows.

    .venv/bin/python scripts/decompose.py data/history data/results/cpsat-w2-120s.jsonl --seconds 60 --limit 12
"""
import argparse, json, multiprocessing as mp, os, statistics, sys
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(__file__))
import bounds, cpsat


def group_bound(job):
    history, slots, group, seconds, workers = job
    # Same vertex ids and weights as the whole window; only group's edges.
    txs = [(s, tx) for s in slots for tx in bounds.load_block(history, s)]
    n, edges, weights = bounds.hypergraph([tx for _, tx in txs])
    limit = bounds.cap(len(edges))
    sub = [e for (s, _), e in zip(txs, edges) if s == group]
    reduced = bounds.reduce(n, sub, weights)
    r = cpsat.solve(reduced, limit, None, seconds, workers)
    return slots[-1], group, r["lb"], r["obj"], r["status"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("history")
    p.add_argument("direct", help="cpsat.py results for the same windows")
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--out", help="write one JSON line per window (window_slots, lb) here")
    args = p.parse_args()

    slots = sorted(int(f[:-5]) for f in os.listdir(args.history) if f.endswith(".json"))
    direct = [json.loads(l) for l in open(args.direct)]
    direct = [d for d in direct if not d["optimal"]][: args.limit]
    jobs = []
    for d in direct:
        if "window_slots" in d:
            w = d["window_slots"]
        else:  # older results files: two-slot windows ending at d["slot"]
            i = slots.index(d["slot"])
            w = slots[i - 1: i + 1]
            d["window_slots"] = w
        jobs += [(args.history, w, g, args.seconds, args.workers) for g in w]
    parts = {}
    with ProcessPoolExecutor(args.jobs, mp_context=mp.get_context("spawn")) as pool:
        for f in as_completed([pool.submit(group_bound, j) for j in jobs]):
            end, group, lb, obj, status = f.result()
            parts.setdefault(end, {})[group] = (lb, status)
    rows = []
    for d in direct:
        decomposed = sum(lb for lb, _ in parts[d["slot"]].values())
        statuses = [st for _, st in parts[d["slot"]].values()]
        rows.append((d, decomposed))
        print(f"window ending {d['slot']}: best {d['best']:4}  direct LB {d['lb']:4}  "
              f"decomposed LB {decomposed:4}  ({'+'.join(str(lb) for lb, _ in parts[d['slot']].values())}, {statuses})")
    if args.out:
        with open(args.out, "w") as f:
            for d, x in rows:
                f.write(json.dumps({"window_slots": d["window_slots"], "lb": x, "direct_lb": d["lb"],
                                    "best": d["best"]}) + "\n")
    better = [r for r in rows if r[1] > r[0]["lb"]]
    gap = lambda best, lb: (best - lb) / best
    print(f"\ndecomposed beat direct on {len(better)}/{len(rows)}")
    print(f"median gap direct {statistics.median(gap(d['best'], d['lb']) for d, _ in rows):.1%} -> "
          f"combined {statistics.median(gap(d['best'], max(d['lb'], x)) for d, x in rows):.1%}")


if __name__ == "__main__":
    main()
