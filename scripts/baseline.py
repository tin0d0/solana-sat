"""Runs Mt-KaHyPar on the same windows the SAT bench solved and compares.

The SAT problem maps exactly onto hypergraph partitioning with the cut
objective: writable accounts are vertices weighted by how many window
transactions they pay for, transactions are hyperedges, k = 4. A partition is
checked against the solver's own cap, ceil(n / k * (1 + eps)), and its cut is
recounted here, so both sides are scored by the same rule.

    .venv/bin/python scripts/baseline.py data/history data/results/sat-w2.jsonl
"""
import json, math, os, statistics, sys, time

import mtkahypar

K, EPS = 4, 0.1


def load_block(folder, slot):
    with open(os.path.join(folder, f"{slot}.json")) as f:
        raw = json.load(f)
    txs = []
    for writes in raw["txs"]:
        seen = []
        for a in writes:  # same rule as the solver: payer first, no repeats
            if a not in seen:
                seen.append(a)
        if seen:
            txs.append(seen)
    return txs


def partition(mtk, txs):
    ids = {}
    edges = [[ids.setdefault(a, len(ids)) for a in tx] for tx in txs]
    weights = [0] * len(ids)
    for e in edges:
        weights[e[0]] += 1
    ctx = mtk.context_from_preset(mtkahypar.PresetType.DEFAULT)
    ctx.set_partitioning_parameters(K, EPS, mtkahypar.Objective.CUT)
    ctx.logging = False
    hg = mtk.create_hypergraph(ctx, len(ids), len(edges), edges, weights, [1] * len(edges))
    started = time.perf_counter()
    part = hg.partition(ctx)
    ms = (time.perf_counter() - started) * 1000
    block = [part.block_id(v) for v in range(len(ids))]
    cut = sum(1 for e in edges if any(block[v] != block[e[0]] for v in e[1:]))
    loads = [0] * K
    for e in edges:
        loads[block[e[0]]] += 1
    cap = (11 * len(edges) + 39) // 40  # exact ceil(n * 1.1 / 4); floats overshoot
    return cut, ms, max(loads) <= cap


def main(history, sat_results):
    mtkahypar.set_seed(1)
    mtk = mtkahypar.initialize(1, False)
    rows = []
    with open(sat_results) as f:
        for line in f:
            r = json.loads(line)
            txs = [tx for s in r["window_slots"] for tx in load_block(history, s)]
            assert len(txs) == r["window_txs"], (r["slot"], len(txs), r["window_txs"])
            cut, ms, balanced = partition(mtk, txs)
            rows.append({**r, "kahypar": {"best": cut, "ms": ms, "balanced": balanced}})
    out = sat_results.replace(".jsonl", "-vs-kahypar.jsonl")
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")

    def summary(name, pick):
        vals = [pick(r) for r in rows]
        found = [v for v in vals if v is not None]
        return name, len(found), statistics.median(found) if found else None

    print(f"{len(rows)} windows, window_txs median {statistics.median(r['window_txs'] for r in rows)}")
    print(f"kahypar balanced on {sum(r['kahypar']['balanced'] for r in rows)}/{len(rows)}, "
          f"median {statistics.median(r['kahypar']['ms'] for r in rows):.1f} ms")
    for name, n, med in [summary("kahypar", lambda r: r["kahypar"]["best"]),
                         summary("sat cold", lambda r: r["cold"]["best"]),
                         summary("sat warm", lambda r: r["warm"]["best"])]:
        print(f"  {name:9} solved {n:3}/{len(rows)}  median cut {med}")
    for side in ("cold", "warm"):
        both = [r for r in rows if r[side]["best"] is not None]
        better = sum(r[side]["best"] < r["kahypar"]["best"] for r in both)
        equal = sum(r[side]["best"] == r["kahypar"]["best"] for r in both)
        ratio = statistics.median(r[side]["best"] / max(r["kahypar"]["best"], 1) for r in both) if both else None
        print(f"  sat {side} vs kahypar: better {better}, equal {equal}, worse {len(both) - better - equal}; "
              f"median cut ratio {ratio:.2f}")
    print(f"wrote {out}")


main(sys.argv[1], sys.argv[2])
