"""Picks the part of the original instance the solver is shown. Untrusted:
the proof is checked against the full original instance, so a mistake here
can only make the proof fail, never make a false claim pass.

The solver gets a relaxation of the original instance, written in the
original variables:
  R1  pins of zero-weight accounts that sit in only one transaction are
      dropped from it (repeated until nothing changes): their constraints
      'c(e) + ~x(payer,k) + x(pin,k) >= 1' are simply left out;
  R2  transactions left with fewer than two accounts lose all their
      constraints;
  R3  accounts left in no transaction lose their one-thread constraints, and
      the weighted ones leave the balance constraints. Those four weakened
      balance constraints are the only ones not copied verbatim; the proof
      derives each from the original one by adding w * (x >= 0) for every
      account removed.
Payers have weight >= 1, so R1 never removes a payer and every kept pin
constraint is an original constraint word for word. Identical transactions
are NOT merged (that would need more than weakening to justify).

Without R1-R3 RoundingSat does not finish on these slots in 5 minutes; with
them it takes seconds.
"""
import collections


def relax(inst):
    """Returns (kept pins by transaction index, set of vertices still used)."""
    weights = inst["weights"]
    pins = {e: list(edge) for e, edge in enumerate(inst["edges"])}
    changed = True
    while changed:
        changed = False
        degree = collections.Counter(v for edge in pins.values() for v in edge)
        for e in list(pins):
            slim = [v for v in pins[e] if not (weights[v] == 0 and degree[v] == 1)]
            if len(slim) < 2:
                del pins[e]
                changed = True
            elif len(slim) < len(pins[e]):
                pins[e] = slim
                changed = True
    for e, edge in pins.items():
        assert edge[0] == inst["edges"][e][0], "a payer was removed"
    used = {v for edge in pins.values() for v in edge}
    return pins, used
