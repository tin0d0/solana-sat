"""Finds a partition of the original slot to put in a certificate. Nothing here
is trusted: it uses the project's own solvers (Mt-KaHyPar, CP-SAT and the
lift in bounds.py), and whatever it returns is checked by check_partition.py.
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bounds, cpsat  # noqa: E402  (project code, untrusted here)


def best_partition(inst, seconds=120, workers=8):
    """Returns (threads by account, cut, loads) of the best balanced partition
    found, judged against inst['cap'] (exact), or None; and solver stats."""
    n, edges, weights = len(inst["accounts"]), inst["edges"], inst["weights"]
    limit = inst["cap"]
    candidates = []
    ub, _ = bounds.upper_bound(n, edges, weights)
    hint = bounds.upper_bound.last_block
    if hint is not None:
        candidates.append(hint)
    reduced = bounds.reduce(n, edges, weights)
    r = cpsat.solve(reduced, limit, hint, seconds, workers)
    if r["assignment"] is not None:
        pool = cpsat._Pool(r["assignment"])
        candidates.append(bounds.lift(n, edges, weights, reduced, pool.true, pool))
    best = None
    for block in candidates:
        loads = [0] * 4
        for e in edges:
            loads[block[e[0]]] += 1
        if max(loads) > limit:
            continue
        cut = sum(1 for e in edges if len({block[v] for v in e}) > 1)
        if best is None or cut < best[1]:
            best = ({a: block[v] for v, a in enumerate(inst["accounts"])}, cut, loads)
    return best, {"kahypar": ub, "cpsat_status": r["status"], "cpsat_obj": r["obj"], "cpsat_bound": r["lb"]}
