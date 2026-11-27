"""Certified optimality gaps for balanced partitioning of Solana slots.

For each window of recorded slots:

  upper bound  Mt-KaHyPar (quality preset, best of 8 seeds): a real,
               balanced partition, so the optimum is at most its cut.
  lower bound  core-guided MaxSAT (RC2 / OLL) on a reduced instance: every
               core it processes proves the optimum is at least its cost.

The problem: writable accounts are vertices, weighted by the window
transactions they pay for; transactions are hyperedges; split them across
K threads so no thread's weight exceeds ceil(n / K * (1 + EPS)), cutting as
few hyperedges as possible.

Reductions, each either exact or a relaxation, so the lower bound stays valid:
  R1 exact       a zero-weight vertex in a single hyperedge is dropped from it;
                 it can always sit with the rest of that hyperedge.
  R2 exact       hyperedges with fewer than two vertices are dropped; they can
                 never be cut.
  R3 relaxation  vertices left in no hyperedge are dropped. Zero-weight ones
                 change nothing; weighted ones are filler that always fits in
                 the leftover capacity when their weights are 1 (exact) and
                 otherwise only loosens the balance (relaxation).
  R4 exact       identical hyperedges merge into one with summed weight.
Symmetry: threads are interchangeable, so the i-th heaviest vertex may be put
on threads 0..i only (i < K - 1). Any partition can be relabelled to satisfy
this, so no optimum is lost.

    .venv/bin/python scripts/bounds.py data/history --window 1 --seconds 60 --sample 40
"""
import argparse, collections, json, math, multiprocessing as mp, os, statistics, sys, threading, time

from fractions import Fraction

# EPS is exact: float maths put ceil(400 / 4 * 1.1) at 111, not 110.
K, EPS = 4, Fraction(1, 10)
# RC2 options. adapt, exhaust and minz make SAT calls the deadline cannot
# interrupt, so they stay off unless asked for.
RC2_OPTIONS = {}


# --------------------------------------------------------------------------
# Data

def load_block(folder, slot):
    with open(os.path.join(folder, f"{slot}.json")) as f:
        raw = json.load(f)
    txs = []
    for writes in raw["txs"]:
        seen = []
        for a in writes:
            if a not in seen:
                seen.append(a)
        if seen:
            txs.append(seen)
    return txs


def hypergraph(txs):
    ids = {}
    edges = [[ids.setdefault(a, len(ids)) for a in tx] for tx in txs]
    weights = [0] * len(ids)
    for e in edges:
        weights[e[0]] += 1
    return len(ids), edges, weights


def cap(n_edges):
    return math.ceil(n_edges * (1 + EPS) / K)


# --------------------------------------------------------------------------
# Reductions

def reduce(n, edges, weights):
    edges = [list(e) for e in edges]
    stats = collections.Counter()
    changed = True
    while changed:
        changed = False
        degree = collections.Counter(v for e in edges for v in e)
        kept = []
        for e in edges:
            slim = [v for v in e if not (weights[v] == 0 and degree[v] == 1)]
            if len(slim) < len(e):
                stats["R1 pins"] += len(e) - len(slim)
                changed = True
            if len(slim) < 2:
                stats["R2 edges"] += 1
                changed = True
                continue
            kept.append(slim)
        edges = kept
    used = sorted({v for e in edges for v in e})
    dropped_weights = [weights[v] for v in range(n) if v not in set(used)]
    exact_filler = all(w <= 1 for w in dropped_weights)
    renumber = {v: i for i, v in enumerate(used)}
    merged = collections.Counter(tuple(sorted(renumber[v] for v in e)) for e in edges)
    stats["R4 merged"] = len(edges) - len(merged)
    return {
        "original": used,
        "n": len(used),
        "edges": [list(e) for e in merged],
        "edge_weights": list(merged.values()),
        "weights": [weights[v] for v in used],
        "exact_filler": exact_filler,
        "stats": dict(stats),
    }


# --------------------------------------------------------------------------
# Upper bound

def upper_bound(n, edges, weights, seeds=8):
    import mtkahypar
    mtk = mtkahypar.initialize(1, False)
    best = None
    started = time.perf_counter()
    for seed in range(seeds):
        mtkahypar.set_seed(seed)
        ctx = mtk.context_from_preset(mtkahypar.PresetType.QUALITY)
        ctx.set_partitioning_parameters(K, float(EPS), mtkahypar.Objective.CUT)
        ctx.logging = False
        hg = mtk.create_hypergraph(ctx, n, len(edges), edges, weights, [1] * len(edges))
        part = hg.partition(ctx)
        block = [part.block_id(v) for v in range(n)]
        loads = [0] * K
        for e in edges:
            loads[block[e[0]]] += 1
        if max(loads) > cap(len(edges)):
            continue
        cut = sum(1 for e in edges if any(block[v] != block[e[0]] for v in e[1:]))
        if best is None or cut < best:
            best, best_block = cut, block
    upper_bound.last_block = best_block if best is not None else None
    return best, (time.perf_counter() - started) * 1000


# --------------------------------------------------------------------------
# Lower bound

def encode(reduced, limit):
    """The reduced instance as weighted MaxSAT; returns (wcnf, pool)."""
    from pysat.formula import IDPool, WCNF
    from pysat.pb import PBEnc

    pool = IDPool()
    a = lambda v, k: pool.id(("a", v, k))
    w = WCNF()
    n, weights = reduced["n"], reduced["weights"]
    for v in range(n):
        w.append([a(v, k) for k in range(K)])
        for i in range(K):
            for j in range(i + 1, K):
                w.append([-a(v, i), -a(v, j)])
    for idx, (e, ew) in enumerate(zip(reduced["edges"], reduced["edge_weights"])):
        u = pool.id(("u", idx))
        for i in range(len(e)):
            x, y = e[i], e[(i + 1) % len(e)]
            for k in range(K):
                w.append([-u, -a(x, k), a(y, k)])
        w.append([u], weight=ew)
    heavy = [v for v in sorted(range(n), key=lambda v: -weights[v]) if weights[v] > 0]
    for i, v in enumerate(heavy[: K - 1]):
        for k in range(i + 1, K):
            w.append([-a(v, k)])
    payers = [v for v in range(n) if weights[v] > 0]
    for k in range(K):
        if sum(weights[v] for v in payers) <= limit:
            break  # every thread can take everything
        enc = PBEnc.atmost(lits=[a(v, k) for v in payers],
                           weights=[weights[v] for v in payers],
                           bound=limit, top_id=pool.top)
        pool.occupy(pool.top + 1, enc.nv)
        pool.top = max(pool.top, enc.nv)
        for c in enc.clauses:
            w.append(c)
    return w, pool


def lower_bound(reduced, limit, seconds):
    w, pool = encode(reduced, limit)

    # RC2's own interrupt is unreliable here, so it runs in a child process
    # that reports every bound as it proves it, and is killed at the deadline.
    # A bound already reported is a finished proof, so it stands.
    ctx = mp.get_context("fork")
    queue = ctx.Queue()
    child = ctx.Process(target=_run_rc2, args=(w, queue), daemon=True)
    started = time.perf_counter()
    child.start()
    progress, optimal, lb, model = [], False, 0, None
    deadline = started + seconds
    while True:
        try:
            kind, value = queue.get(timeout=max(0.01, deadline - time.perf_counter()))
        except Exception:
            break  # deadline
        if kind == "core":
            lb = value
            progress.append(((time.perf_counter() - started) * 1000, value))
        else:
            if value is not None:
                optimal, (lb, model) = True, value
            break
    if child.is_alive():
        child.kill()
    child.join()
    return {
        "lb": lb,
        "optimal": optimal,
        "model": model,
        "pool": pool,
        "ms": (time.perf_counter() - started) * 1000,
        "cores": len(progress),
        "progress": progress[-200:],
        "vars": pool.top,
        "clauses": len(w.hard) + len(w.soft),
    }


def _run_rc2(wcnf, queue):
    from pysat.examples.rc2 import RC2

    class Tracked(RC2):
        def process_core(self):
            super().process_core()
            queue.put(("core", self.cost))

    rc2 = Tracked(wcnf, solver="cd19", **RC2_OPTIONS)
    model = rc2.compute()
    queue.put(("done", (rc2.cost, model) if model is not None else None))


# --------------------------------------------------------------------------

def lift(n, edges, weights, reduced, model, pool):
    true = {l for l in model if l > 0}
    block = [None] * n
    for i, v in enumerate(reduced["original"]):
        block[v] = next(k for k in range(K) if pool.id(("a", i, k)) in true)
    # Payer-only accounts dropped by R3 fill whatever capacity is left.
    loads = [0] * K
    for v in range(n):
        if block[v] is not None:
            loads[block[v]] += weights[v]
    for v in sorted((v for v in range(n) if block[v] is None and weights[v] > 0), key=lambda v: -weights[v]):
        k = min(range(K), key=lambda k: loads[k])
        block[v] = k
        loads[k] += weights[v]
    # Zero-weight vertices the reductions removed follow the transaction they
    # sat in; repeat until nothing changes, since removals were chained.
    incident = [[] for _ in range(n)]
    for e in edges:
        for v in e:
            incident[v].append(e)
    changed = True
    while changed:
        changed = False
        for v in range(n):
            if block[v] is None and weights[v] == 0:
                seen = {block[u] for e in incident[v] for u in e if block[u] is not None}
                if len(seen) == 1:
                    block[v], changed = seen.pop(), True
    for v in range(n):
        if block[v] is None and weights[v] == 0:
            block[v] = 0
    return block


def check(edges, block):
    limit = cap(len(edges))
    loads = [0] * K
    for e in edges:
        loads[block[e[0]]] += 1
    cut = sum(1 for e in edges if any(block[v] != block[e[0]] for v in e[1:]))
    return cut, loads, limit



def solve_window(job):
    history, slots, seconds = job
    txs = [tx for s in slots for tx in load_block(history, s)]
    n, edges, weights = hypergraph(txs)
    limit = cap(len(edges))
    ub, ub_ms = upper_bound(n, edges, weights)
    reduced = reduce(n, edges, weights)
    lb = lower_bound(reduced, limit, seconds)
    model, pool = lb.pop("model"), lb.pop("pool")
    lifted = None
    if model is not None:
        # The reduced optimum lifted back to the original slot, checked from
        # scratch. Only a balanced partition reaching the bound counts.
        block = lift(n, edges, weights, reduced, model, pool)
        cut, loads, _ = check(edges, block)
        lifted = {"cut": cut, "balanced": max(loads) <= limit}
        lb["optimal"] = lifted["balanced"] and cut == lb["lb"]
    best = min([c for c in (ub, lifted and lifted["balanced"] and lifted["cut"]) if c is not None and c is not False])
    return {
        "best": best, "lifted": lifted,
        "slot": slots[-1], "window_slots": slots, "txs": len(edges), "accounts": n, "cap": limit,
        "reduced": {k: (len(v) if k == "edges" else v) for k, v in reduced.items()
                    if k in ("n", "edges", "exact_filler", "stats")},
        "ub": ub, "ub_ms": ub_ms, **{f"lb_{k}" if k != "lb" else "lb": v for k, v in lb.items()},
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("history")
    p.add_argument("--window", type=int, default=1)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--sample", type=int, default=40, help="windows, evenly spaced")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--out", default="data/results")
    args = p.parse_args()

    slots = sorted(int(f[:-5]) for f in os.listdir(args.history) if f.endswith(".json"))
    ends = list(range(args.window - 1, len(slots)))
    step = max(1, len(ends) // args.sample)
    jobs = [(args.history, slots[i - args.window + 1: i + 1], args.seconds) for i in ends[::step][: args.sample]]
    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(args.out, f"bounds-w{args.window}-{int(args.seconds)}s.jsonl")
    rows = []
    # Executor workers, unlike Pool's, may start the RC2 child processes.
    from concurrent.futures import ProcessPoolExecutor, as_completed
    with ProcessPoolExecutor(args.jobs, mp_context=mp.get_context("spawn")) as pool, open(out, "w") as f:
        for future in as_completed([pool.submit(solve_window, job) for job in jobs]):
            r = future.result()
            rows.append(r)
            f.write(json.dumps(r) + "\n"); f.flush()
            gap = (r["best"] - r["lb"]) / r["best"] if r["best"] else 0
            print(f"slot {r['slot']} txs {r['txs']:4} -> reduced {r['reduced']['edges']:4} edges  "
                  f"kahypar {r['ub']:4} best {r['best']:4} LB {r['lb']:4} gap {gap:6.1%} "
                  f"{'OPT' if r['lb_optimal'] else ''}", flush=True)

    gaps = [(r["best"] - r["lb"]) / r["best"] for r in rows if r["best"]]
    opt = [r for r in rows if r["lb_optimal"]]
    print(f"\n{len(rows)} windows of {args.window} slot(s), {args.seconds:.0f}s each")
    print(f"  proved optimal (verified partition): {len(opt)}; Mt-KaHyPar was optimal on {sum(r['ub'] == r['best'] for r in opt)} of them")
    print(f"  Mt-KaHyPar above the proven floor: median {statistics.median((r['ub'] - r['lb']) / r['ub'] for r in rows):.1%}")
    print(f"  median gap {statistics.median(gaps):.1%}, mean {statistics.mean(gaps):.1%}, max {max(gaps):.1%}")
    print(f"  median reduction {statistics.median(r['reduced']['edges'] / r['txs'] for r in rows):.1%} of edges kept")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
