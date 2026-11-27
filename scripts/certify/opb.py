"""The decision 'is there a balanced partition of the slot cutting at most B
transactions?' as a linear pseudo-Boolean (OPB) instance, written straight
from instance.py's reading of the raw block: no reductions, no symmetry
breaking.

Variables (OPB needs plain x<number> names):
  x[v*K + k + 1]      account v is on thread k            (v < n, k < K)
  x[n*K + e + 1]      transaction e is allowed to be cut  (e < m)

Constraints, in this order (VeriPB numbers them 1.. in this order):
  1. for each v:      +1 x(v,0) +1 x(v,1) +1 x(v,2) +1 x(v,3) >= 1
                      -1 x(v,0) -1 x(v,1) -1 x(v,2) -1 x(v,3) >= -1
                      (exactly one thread)
  2. for each k:      -sum_v w(v) x(v,k) >= -cap          (load <= cap;
                      accounts with w(v) = 0 omitted)
  3. for each transaction e = (u, v1, v2, ...) in block order, each i >= 1,
     each k:          c(e) + ~x(u,k) + x(vi,k) >= 1
                      (if e is not allowed to be cut, every account of e is
                      on the payer u's thread)
  4. -sum_e c(e) >= -B                                     (cut <= B)

Soundness of 'UNSAT => no balanced partition with cut <= B': given such a
partition, set x(v,k) = [v on k] and c(e) = [e is cut]. Then 1 and 2 hold by
definition, 3 holds since an uncut e has all its accounts on one thread, and
4 holds since at most B transactions are cut. So the instance would be
satisfiable.
"""
from instance import K


def var(n, v, k):
    return v * K + k + 1


def cvar(n, e):
    return n * K + e + 1


def constraints(inst, bound):
    """[(tag, line)]: tag is ('one', v) | ('load', k) | ('pin', e, w) | ('cut',)."""
    n, edges, weights, cap = len(inst["accounts"]), inst["edges"], inst["weights"], inst["cap"]
    out = []
    for v in range(n):
        out.append((("one", v), " ".join(f"+1 x{var(n, v, k)}" for k in range(K)) + " >= 1 ;"))
        out.append((("one", v), " ".join(f"-1 x{var(n, v, k)}" for k in range(K)) + " >= -1 ;"))
    for k in range(K):
        out.append((("load", k), load_line(inst, k, range(n))))
    for e, edge in enumerate(edges):
        u = edge[0]
        for w in edge[1:]:
            for k in range(K):
                out.append((("pin", e, w), f"+1 x{cvar(n, e)} +1 ~x{var(n, u, k)} +1 x{var(n, w, k)} >= 1 ;"))
    out.append((("cut",), " ".join(f"-1 x{cvar(n, e)}" for e in range(len(edges))) + f" >= -{bound} ;"))
    return out


def load_line(inst, k, vertices):
    n, weights = len(inst["accounts"]), inst["weights"]
    terms = [f"-{weights[v]} x{var(n, v, k)}" for v in vertices if weights[v] > 0]
    return " ".join(terms) + f" >= -{inst['cap']} ;"


def write(inst, lines, path, comment=""):
    n, edges = len(inst["accounts"]), inst["edges"]
    nvars = n * K + len(edges)
    intsize = max(sum(inst["weights"]), len(edges), inst["cap"]).bit_length()
    with open(path, "w") as f:
        f.write(f"* #variable= {nvars} #constraint= {len(lines)} #equal= 0 intsize= {intsize}\n")
        if comment:
            f.write(f"* {comment}\n")
        f.write("\n".join(lines) + "\n")
    return nvars, len(lines)


def symmetry_breaking(inst, count=K - 1):
    """Value precedence on the `count` heaviest accounts: the i-th may only use
    threads 0..i. Threads are interchangeable (every constraint above is
    mapped onto another constraint above by renaming threads), so this loses
    no solution, and the proof does not take that on trust: each unit is
    derived with VeriPB's redundance rule, whose witness is the swap of two
    threads.

    Returns (heavy accounts, [(constraint, witness)] in derivation order).
    Deriving 'v_i not on thread j' (j from K-1 down to i+1) uses the swap of
    threads j-1 and j: if v_i is on j, swapping the two threads gives another
    solution with v_i on j-1, and the set of units derived before is mapped
    onto itself (each forbids either a thread other than j-1 and j, or, for an
    earlier account, both of them).
    """
    n, weights = len(inst["accounts"]), inst["weights"]
    heavy = sorted(range(n), key=lambda v: (-weights[v], v))[:count]
    steps = []
    for i, v in enumerate(heavy):
        for j in range(K - 1, i, -1):
            swap = " ".join(f"x{var(n, u, j - 1)} -> x{var(n, u, j)} x{var(n, u, j)} -> x{var(n, u, j - 1)}"
                            for u in range(n))
            steps.append((f"+1 ~x{var(n, v, j)} >= 1 ;", swap))
    return heavy, steps
