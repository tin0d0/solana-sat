"""Closes the optimality gap from both sides with CP-SAT.

Same reduced instance as bounds.py, as a CP-SAT model:
  x[v][k]   vertex v on thread k, exactly one per vertex
  z[e][k]   hyperedge e lies wholly on thread k (implies x[v][k] for v in e)
  u[e]      = sum_k z[e][k], e is uncut
  minimise  sum_e w_e * (1 - u[e]), subject to each thread's payer weight <= cap
plus the same thread symmetry breaking. It starts from Mt-KaHyPar's best
partition (relabelled to respect the symmetry breaking) and reports the best
solution and the best proven bound over time. A claimed optimum is lifted to
the original slot and checked with bounds.check before it counts.

CP-SAT's bound comes without a checkable proof certificate, unlike a core
from RC2; optimal *solutions* are still verified independently here.

    .venv/bin/python scripts/cpsat.py data/history --seconds 120 --workers 6 --jobs 4
"""
import argparse, json, math, multiprocessing as mp, os, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(__file__))
import bounds
from bounds import K


def relabel_for_symmetry(block_of, heavy):
    """Renames threads by first use among the heaviest vertices, so the i-th
    heaviest is on a thread <= i, as the model's symmetry breaking demands."""
    mapping = {}
    for v in heavy:
        b = block_of[v]
        if b not in mapping:
            mapping[b] = len(mapping)
    for b in range(K):
        if b not in mapping:
            mapping[b] = len(mapping)
    return [mapping[b] for b in block_of]


def solve(reduced, limit, hint_original, seconds, workers):
    from ortools.sat.python import cp_model

    n, weights = reduced["n"], reduced["weights"]
    m = cp_model.CpModel()
    x = [[m.NewBoolVar(f"x{v}_{k}") for k in range(K)] for v in range(n)]
    for v in range(n):
        m.AddExactlyOne(x[v])
    uncut = []
    for i, e in enumerate(reduced["edges"]):
        zs = []
        for k in range(K):
            z = m.NewBoolVar(f"z{i}_{k}")
            for v in e:
                m.AddImplication(z, x[v][k])
            zs.append(z)
        u = m.NewBoolVar(f"u{i}")
        m.Add(u == sum(zs))
        uncut.append(u)
    payers = [v for v in range(n) if weights[v] > 0]
    for k in range(K):
        m.Add(sum(weights[v] * x[v][k] for v in payers) <= limit)
    heavy = [v for v in sorted(range(n), key=lambda v: -weights[v]) if weights[v] > 0][: K - 1]
    for i, v in enumerate(heavy):
        for k in range(i + 1, K):
            m.Add(x[v][k] == 0)
    total = sum(reduced["edge_weights"])
    m.Minimize(total - sum(w * u for w, u in zip(reduced["edge_weights"], uncut)))

    if hint_original is not None:
        hint = relabel_for_symmetry([hint_original[v] for v in reduced["original"]], heavy)
        for v in range(n):
            for k in range(K):
                m.AddHint(x[v][k], hint[v] == k)

    progress = []
    started = time.perf_counter()

    class Log(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            progress.append(((time.perf_counter() - started) * 1000,
                             int(self.ObjectiveValue()), int(self.BestObjectiveBound())))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 1
    status = solver.Solve(m, Log())
    found = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    model = None
    if found:
        # Back to the literal layout bounds.lift expects: positive ids for true.
        model = {(v, k) for v in range(n) for k in range(K) if solver.Value(x[v][k])}
    return {
        "status": solver.StatusName(status),
        "obj": int(solver.ObjectiveValue()) if found else None,
        "lb": max(0, math.ceil(solver.BestObjectiveBound() - 1e-6)),  # a cut is never negative; ceil is valid for an integer objective
        "ms": (time.perf_counter() - started) * 1000,
        "progress": progress[-100:],
        "assignment": model,
    }


class _Pool:
    """Lets bounds.lift read a CP-SAT assignment through its pool.id API."""
    def __init__(self, assignment):
        self.ids = {}
        self.true = []
        for v, k in assignment:
            self.true.append(self.id(("a", v, k)))

    def id(self, key):
        return self.ids.setdefault(key, len(self.ids) + 1)


def solve_window(job):
    history, slots, seconds, workers = job
    txs = [tx for s in slots for tx in bounds.load_block(history, s)]
    n, edges, weights = bounds.hypergraph(txs)
    limit = bounds.cap(len(edges))
    ub, ub_ms = bounds.upper_bound(n, edges, weights)
    hint = bounds.upper_bound.last_block
    reduced = bounds.reduce(n, edges, weights)
    r = solve(reduced, limit, hint, seconds, workers)
    lifted, best = None, ub
    if r["assignment"] is not None:
        pool = _Pool(r["assignment"])
        block = bounds.lift(n, edges, weights, reduced, pool.true, pool)
        cut, loads, _ = bounds.check(edges, block)
        lifted = {"cut": cut, "balanced": max(loads) <= limit}
        if lifted["balanced"]:
            best = min(best, cut)
    optimal = lifted is not None and lifted["balanced"] and lifted["cut"] == r["lb"]
    r.pop("assignment")
    return {"slot": slots[-1], "txs": len(edges), "kahypar": ub, "kahypar_ms": ub_ms,
            "best": best, "lb": r["lb"], "optimal": optimal, "lifted": lifted, "cpsat": r}


def runs(slots):
    """Splits sorted slots into maximal runs of consecutive slot numbers."""
    out = []
    for s in slots:
        if out and s == out[-1][-1] + 1:
            out[-1].append(s)
        else:
            out.append([s])
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("history")
    p.add_argument("--window", type=int, default=1)
    p.add_argument("--seconds", type=float, default=120)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--sample", type=int, default=40)
    p.add_argument("--compare", help="a bounds.py results file over the same slots")
    p.add_argument("--runs", action="store_true",
                   help="history holds runs of consecutive blocks (record_history.py --spread-days); "
                        "use the first --window blocks of every run")
    p.add_argument("--out", default="data/results")
    args = p.parse_args()

    slots = sorted(int(f[:-5]) for f in os.listdir(args.history) if f.endswith(".json"))
    if args.runs:
        windows = [run[: args.window] for run in runs(slots) if len(run) >= args.window]
    else:
        ends = list(range(args.window - 1, len(slots)))
        step = max(1, len(ends) // args.sample)
        windows = [slots[i - args.window + 1: i + 1] for i in ends[::step][: args.sample]]
    jobs = [(args.history, w, args.seconds, args.workers) for w in windows]
    tag = os.path.basename(os.path.normpath(args.history))
    out = os.path.join(args.out, f"cpsat-{tag}-w{args.window}-{int(args.seconds)}s.jsonl")
    rows = []
    with ProcessPoolExecutor(args.jobs, mp_context=mp.get_context("spawn")) as pool, open(out, "w") as f:
        for future in as_completed([pool.submit(solve_window, j) for j in jobs]):
            r = future.result()
            r["window_slots"] = next(j[1] for j in jobs if j[1][-1] == r["slot"])
            rows.append(r)
            f.write(json.dumps(r) + "\n"); f.flush()
            gap = (r["best"] - r["lb"]) / r["best"] if r["best"] else 0
            print(f"slot {r['slot']} txs {r['txs']:4} kahypar {r['kahypar']:4} best {r['best']:4} "
                  f"LB {r['lb']:4} gap {gap:6.1%} {'OPT' if r['optimal'] else ''}", flush=True)

    gaps = [(r["best"] - r["lb"]) / r["best"] for r in rows if r["best"]]
    opt = [r for r in rows if r["optimal"]]
    print(f"\n{len(rows)} windows, CP-SAT {args.seconds:.0f}s x {args.workers} workers")
    print(f"  proved optimal (verified partition): {len(opt)}; Mt-KaHyPar optimal on {sum(r['kahypar'] == r['best'] for r in opt)}")
    print(f"  CP-SAT beat Mt-KaHyPar on {sum(r['best'] < r['kahypar'] for r in rows)}; "
          f"median improvement {statistics.median((r['kahypar'] - r['best']) / max(r['kahypar'], 1) for r in rows):.1%}")
    print(f"  median gap {statistics.median(gaps):.1%}, max {max(gaps):.1%}")
    if args.compare:
        old = {json.loads(l)["slot"]: json.loads(l) for l in open(args.compare)}
        both = [(r, old[r["slot"]]) for r in rows if r["slot"] in old]
        print(f"  vs RC2 ({args.compare}): higher floor on {sum(r['lb'] > o['lb'] for r, o in both)}/{len(both)}, "
              f"median floor {statistics.median(r['lb'] for r, _ in both)} vs {statistics.median(o['lb'] for _, o in both)}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
