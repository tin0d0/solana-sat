"""Optimal replay of real Solana blocks on N threads, against Agave.

Two problems per block, durations = compute units consumed (at least 1):

  ordered  conflicting transactions run in block order (what a replaying
           validator must do). Optimum is the best any replay scheduler can
           reach on the block as given.
  reorder  conflicting transactions must not overlap, in either order (the
           same transactions, ordered differently by the leader). Optimum is
           the fastest replay the block's contents allow.

Conflict: two transactions touch an account and at least one writes it.

Lower bounds, each simple enough to check by hand:
  ordered  max(critical path in block order, ceil(total / N))
  reorder  max(busiest account: its writers in series plus its longest
           reader, longest transaction, ceil(total / N))
CP-SAT then searches for a better schedule and a better bound, starting
from Agave's schedule (feasible for both problems). Every schedule it
reports is written out with start times for scripts/verify_replay.py.

    .venv/bin/python scripts/replay_opt.py data/month-locks data/results/agave-month.jsonl --threads 12 --seconds 60
"""
import argparse, collections, json, math, multiprocessing as mp, os, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed


def load(folder, slot):
    with open(os.path.join(folder, f"{slot}.json")) as f:
        return json.load(f)["txs"]


def accounts(txs):
    """account -> (writers, readers) as transaction indices."""
    acc = collections.defaultdict(lambda: ([], []))
    for i, t in enumerate(txs):
        w = set(t["w"])
        for a in w:
            acc[a][0].append(i)
        for a in set(t["r"]) - w:
            acc[a][1].append(i)
    return {a: v for a, v in acc.items() if v[0]}  # read-only accounts never conflict


def ordered_predecessors(txs):
    """For each transaction, the earlier ones it conflicts with (transitively
    reduced per account: last writer, and readers since it)."""
    last_w, readers = {}, collections.defaultdict(list)
    preds = [set() for _ in txs]
    for i, t in enumerate(txs):
        w, r = set(t["w"]), set(t["r"]) - set(t["w"])
        for a in w:
            if a in last_w:
                preds[i].add(last_w[a])
            preds[i].update(readers[a])
            readers[a] = []
            last_w[a] = i
        for a in r:
            if a in last_w:
                preds[i].add(last_w[a])
            readers[a].append(i)
    return preds


def lower_bounds(txs, dur, n, critical_path):
    load = math.ceil(sum(dur) / n)
    hot = 0
    for writers, readers in accounts(txs).values():
        hot = max(hot, sum(dur[i] for i in writers) + max((dur[i] for i in readers), default=0))
    return {"ordered": max(critical_path, load), "reorder": max(hot, max(dur), load)}


def solve(txs, dur, n, problem, hint, seconds, workers):
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    horizon = sum(dur)
    start = [m.NewIntVar(0, horizon, f"s{i}") for i in range(len(txs))]
    iv = [m.NewIntervalVar(start[i], dur[i], start[i] + dur[i], f"i{i}") for i in range(len(txs))]
    end = m.NewIntVar(0, horizon, "makespan")
    for i in range(len(txs)):
        m.Add(start[i] + dur[i] <= end)
    m.AddCumulative(iv, [1] * len(txs), n)
    if problem == "ordered":
        for i, ps in enumerate(ordered_predecessors(txs)):
            for p in ps:
                m.Add(start[i] >= start[p] + dur[p])
    else:
        for writers, readers in accounts(txs).values():
            if len(writers) + len(readers) < 2:
                continue
            # Writers exclude everyone on the account; readers share.
            cap = max(len(readers), 1)
            m.AddCumulative([iv[i] for i in writers + readers],
                            [cap] * len(writers) + [1] * len(readers), cap)
    for i, s in enumerate(hint):
        m.AddHint(start[i], s)
    m.Minimize(end)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 1
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    return {"makespan": int(solver.Value(end)), "bound": max(0, math.ceil(solver.BestObjectiveBound() - 1e-6)),
            "optimal": status == cp_model.OPTIMAL, "starts": [int(solver.Value(s)) for s in start]}


def run(job):
    folder, agave, n, seconds, workers = job
    txs = load(folder, agave["slot"])
    dur = [max(t["cu"], 1) for t in txs]
    hint = agave["starts"][str(n)]
    agave_ms = agave["agave"][str(n)]
    lbs = lower_bounds(txs, dur, n, agave["critical_path"])
    out = {"slot": agave["slot"], "txs": len(txs), "threads": n, "total_cu": sum(dur), "agave": agave_ms}
    # An ordered schedule is also a valid reordered one, so the reorder
    # search starts from (and can never end worse than) the ordered result.
    best_starts, best_ms = hint, agave_ms
    for problem in ("ordered", "reorder"):
        lb = lbs[problem]
        if best_ms == lb:  # meets a hand-checkable bound: optimal, no search needed
            out[problem] = {"makespan": best_ms, "lb": lb, "simple_lb": lb, "optimal": True,
                            "by": "bound", "starts": best_starts}
            continue
        r = solve(txs, dur, n, problem, best_starts, seconds, workers)
        if r and r["makespan"] < best_ms:
            best_ms, best_starts = r["makespan"], r["starts"]
        bound = max(lb, r["bound"] if r else 0)
        out[problem] = {"makespan": best_ms, "lb": bound, "simple_lb": lb, "optimal": best_ms == bound,
                        "by": "cp-sat", "starts": best_starts}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("blocks")
    p.add_argument("agave", help="agave-replay-sim output with --starts")
    p.add_argument("--threads", type=int, default=12)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", default="data/results")
    args = p.parse_args()
    rows = [json.loads(l) for l in open(args.agave)]
    if args.limit:
        rows = rows[: args.limit]
    out = os.path.join(args.out, f"replay-opt-n{args.threads}-{int(args.seconds)}s.jsonl")
    results = []
    with ProcessPoolExecutor(args.jobs, mp_context=mp.get_context("spawn")) as pool, open(out, "w") as f:
        futures = [pool.submit(run, (args.blocks, r, args.threads, args.seconds, args.workers)) for r in rows]
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            f.write(json.dumps(r) + "\n"); f.flush()
            o, q = r["ordered"], r["reorder"]
            print(f"slot {r['slot']} txs {r['txs']:4} agave {r['agave']/1e6:6.2f}M | ordered opt {o['makespan']/1e6:6.2f}M "
                  f"lb {o['lb']/1e6:6.2f}M | reorder best {q['makespan']/1e6:6.2f}M lb {q['lb']/1e6:6.2f}M", flush=True)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
