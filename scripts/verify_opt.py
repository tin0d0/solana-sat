"""Turns RC2's optimum on a reduced instance back into a partition of the
original slot and checks it independently: balance against the cap, and the
cut counted over the original transactions.

    .venv/bin/python scripts/verify_opt.py data/history 474291439 474291516
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import bounds
from pysat.examples.rc2 import RC2


def lift(n, edges, weights, reduced, model, pool):
    true = {l for l in model if l > 0}
    block = [None] * n
    for i, v in enumerate(reduced["original"]):
        block[v] = next(k for k in range(bounds.K) if pool.id(("a", i, k)) in true)
    # Payer-only accounts dropped by R3 fill whatever capacity is left.
    loads = [0] * bounds.K
    for v in range(n):
        if block[v] is not None:
            loads[block[v]] += weights[v]
    for v in sorted((v for v in range(n) if block[v] is None and weights[v] > 0), key=lambda v: -weights[v]):
        k = min(range(bounds.K), key=lambda k: loads[k])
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
    cap = bounds.cap(len(edges))
    loads = [0] * bounds.K
    for e in edges:
        loads[block[e[0]]] += 1
    cut = sum(1 for e in edges if any(block[v] != block[e[0]] for v in e[1:]))
    return cut, loads, cap


for slot in map(int, sys.argv[2:]):
    txs = bounds.load_block(sys.argv[1], slot)
    n, edges, weights = bounds.hypergraph(txs)
    reduced = bounds.reduce(n, edges, weights)
    w, pool = bounds.encode(reduced, bounds.cap(len(edges)))
    rc2 = RC2(w, solver="cd19")
    model = rc2.compute()
    block = lift(n, edges, weights, reduced, model, pool)
    cut, loads, cap = check(edges, block)
    ub, _ = bounds.upper_bound(n, edges, weights)
    print(f"slot {slot}: relaxed optimum {rc2.cost}; lifted partition cut {cut}, loads {loads} (cap {cap}, "
          f"{'balanced' if max(loads) <= cap else 'UNBALANCED'}); Mt-KaHyPar {ub}")
