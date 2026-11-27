"""The lower half of a certificate: 'no balanced partition cuts <= B'.

  make_instance  block file -> the decision instance (OPB) for the ORIGINAL
                 slot; deterministic, so a checker rebuilds it from the block
                 and compares bytes
  prove          RoundingSat, with proof logging, on a relaxation of it (see
                 reduce.py), renumbered compactly, plus symmetry-breaking
                 units; its proof is then rewritten into a proof about
                 instance.opb itself, by first deriving every solver input
                 constraint that is not an instance constraint verbatim:
                   pol  balance constraints without the dropped accounts
                        (instance constraint + w * literal axiom x >= 0), and
                        the cut bound without dropped transactions
                   rup  pin constraints anchored on the lowest-numbered account
                        instead of the payer: c + ~x(a,k) + x(b,k) >= 1 follows
                        by unit propagation from a's and b's constraints with
                        the payer and the one-thread constraints
                   red  the symmetry-breaking units (witness: a thread swap)
                 then RoundingSat's own steps with variables renamed back and
                 constraint IDs renumbered
  check          VeriPB on instance.opb + proof.pbp
"""
import os, re, shutil, subprocess, time

import instance, opb, reduce

PROOF_HEADER = "pseudo-Boolean proof version 2.0"


class Interrupted(Exception):
    """A tool was killed from outside: no verdict either way."""


def make_instance(block_path, bound, path):
    inst = instance.read(block_path)
    tagged = opb.constraints(inst, bound)
    opb.write(inst, [l for _, l in tagged], path,
              f"slot {inst['slot']}: balanced {instance.K}-way partition, cap {inst['cap']}, cut <= {bound}")
    return inst, tagged


def prove(block_path, bound, folder, tools, seconds, max_proof_bytes=3 * 10**9):
    t0 = time.perf_counter()
    inst, tagged = make_instance(block_path, bound, os.path.join(folder, "instance.opb"))
    n, weights, cap = len(inst["accounts"]), inst["weights"], inst["cap"]
    N = len(tagged)
    ids = {}  # instance constraint line -> its ID (first occurrence)
    for i, (_, line) in enumerate(tagged):
        ids.setdefault(line, i + 1)
    load_ids = [i + 1 for i, (tag, _) in enumerate(tagged) if tag[0] == "load"]
    cut_id = N

    # The relaxation, renumbered compactly: vertex j = order[j], transaction
    # f = kept[f], pins sorted so each constraint is anchored on the
    # lowest-numbered account (RoundingSat is far faster that way than with
    # the payer as anchor).
    pins, used = reduce.relax(inst)
    order, kept = sorted(used), sorted(pins)
    pos = {v: j for j, v in enumerate(order)}
    small = {"slot": inst["slot"], "accounts": [inst["accounts"][v] for v in order],
             "edges": [sorted(pos[v] for v in pins[e]) for e in kept],
             "weights": [weights[v] for v in order], "cap": cap}
    nc = len(order)

    def to_orig(var):  # compact variable number -> instance variable number
        if var <= nc * instance.K:
            j, k = divmod(var - 1, instance.K)
            return opb.var(n, order[j], k)
        return opb.cvar(n, kept[var - nc * instance.K - 1])

    def lit_orig(tok):
        neg = tok.startswith("~")
        return ("~" if neg else "") + f"x{to_orig(int(tok.lstrip('~')[1:]))}"

    def line_orig(line):
        return " ".join(lit_orig(t) if t.lstrip("~").startswith("x") else t for t in line.split(" "))

    # Each solver input constraint, in instance variables, must be an
    # instance constraint or follow from one by a step written before the
    # solver's proof.
    pre, next_id, solver_ids = [], N, []
    dropped_weighted = [v for v in range(n) if v not in used and weights[v] > 0]
    dropped_edges = [e for e in range(len(inst["edges"])) if e not in pins]
    small_tagged = opb.constraints(small, bound)
    for tag, line in small_tagged:
        orig = line_orig(line)
        if orig in ids:
            solver_ids.append(ids[orig])
            continue
        if tag[0] == "load":
            k = tag[1]
            step = f"pol {load_ids[k]} " + " ".join(f"x{opb.var(n, v, k)} {weights[v]} * +" for v in dropped_weighted)
        elif tag[0] == "cut":
            step = f"pol {cut_id} " + " ".join(f"x{opb.cvar(n, e)} +" for e in dropped_edges)
        elif tag[0] == "pin":
            step = f"rup {orig}"  # c + ~x(a,k) + x(b,k): a and b both on the payer's thread unless cut
        else:
            raise RuntimeError(f"no justification for solver constraint {orig}")
        pre.append(step)
        next_id += 1
        solver_ids.append(next_id)
    heavy, steps = opb.symmetry_breaking(small)
    for i, v in enumerate(heavy):  # the same units, derived on the instance
        for j in range(instance.K - 1, i, -1):
            w = order[v]
            swap = " ".join(f"x{opb.var(n, u, j - 1)} -> x{opb.var(n, u, j)} x{opb.var(n, u, j)} -> x{opb.var(n, u, j - 1)}"
                            for u in range(n))
            pre.append(f"red +1 ~x{opb.var(n, w, j)} >= 1 ; {swap}")
            next_id += 1
            solver_ids.append(next_id)
    solver_lines = [l for _, l in small_tagged] + [c for c, _ in steps]
    Ns = len(solver_lines)
    shift = next_id - Ns  # solver-derived ID j becomes j + shift

    solver_in = os.path.join(folder, "solver-input.opb")
    opb.write(small, solver_lines, solver_in, "relaxation of instance.opb, renumbered, + symmetry-breaking units (solver input only)")
    solver_proof = os.path.join(folder, "solver.pbp")
    t1 = time.perf_counter()
    # The proof log can grow by GBs a minute, so the solver is stopped once
    # the log passes max_proof_bytes (reported as TOO_BIG, never as proved).
    proc = subprocess.Popen([os.path.join(tools, "bin", "roundingsat"), "--verbosity=0",
                             f"--proof-log={solver_proof}", solver_in],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    stop = None
    while proc.poll() is None:
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        if proc.poll() is not None:
            break
        if time.perf_counter() - t1 > seconds:
            stop = "TIMEOUT"
        elif os.path.exists(solver_proof) and os.path.getsize(solver_proof) > max_proof_bytes:
            stop = "TOO_BIG"
        if not stop and shutil.disk_usage(folder).free < 10e9:
            proc.kill()
            proc.wait()
            os.remove(solver_proof)
            raise Interrupted("free disk fell below 10 GB")
        if stop:
            proc.kill()
            proc.wait()
            if os.path.exists(solver_proof):
                os.remove(solver_proof)
            return {"answer": stop, "solve_s": time.perf_counter() - t1, "max_proof_bytes": max_proof_bytes}
    out = proc.stdout.read()
    if proc.returncode < 0:
        raise Interrupted(f"RoundingSat ended by signal {-proc.returncode}")
    t2 = time.perf_counter()
    answer = next((l[2:].strip() for l in out.splitlines() if l.startswith("s ")), "UNKNOWN")
    if answer not in ("UNSATISFIABLE", "SATISFIABLE"):
        # RoundingSat traps SIGTERM/SIGINT and answers UNKNOWN: no verdict
        if os.path.exists(solver_proof):
            os.remove(solver_proof)
        raise Interrupted(f"RoundingSat answered {answer} (exit {proc.returncode})")
    result = {"answer": answer, "encode_s": t1 - t0, "solve_s": t2 - t1,
              "instance_constraints": N, "solver_constraints": Ns, "bridge_steps": len(pre),
              "relaxation": {"accounts": nc, "transactions": len(kept),
                             "dropped_weighted_accounts": len(dropped_weighted)},
              "symmetry_breaking": [inst["accounts"][order[v]] for v in heavy]}
    if answer != "UNSATISFIABLE":
        os.remove(solver_proof)
        return result

    def rid(tok):
        j = int(tok)
        return str(solver_ids[j - 1] if j <= Ns else j + shift)

    with open(solver_proof) as f, open(os.path.join(folder, "proof.pbp"), "w") as o:
        head = [f.readline().rstrip("\n"), f.readline().rstrip("\n")]
        if head != [PROOF_HEADER, f"f {Ns}"]:
            raise RuntimeError(f"unexpected solver proof header: {head}")
        o.write(f"{PROOF_HEADER}\nf {N}\n")
        for s in pre:
            o.write(s + "\n")
        for line in f:
            o.write(renumber(line.rstrip("\n"), rid, lit_orig) + "\n")
    os.remove(solver_proof)
    result["rewrite_s"] = time.perf_counter() - t2
    return result


def renumber(line, rid, lit):
    """Renumbers the constraint IDs and renames the variables in one
    RoundingSat proof line."""
    toks = line.split(" ")
    kind = toks[0]
    if kind == "p" or kind == "pol":
        out = [kind]
        body = toks[1:]
        for i, t in enumerate(body):
            nxt = body[i + 1] if i + 1 < len(body) else ""
            if t.isdigit() and nxt not in ("*", "d"):
                out.append(rid(t))   # a constraint ID
            elif t.lstrip("~").startswith("x"):
                out.append(lit(t))   # a literal axiom
            else:
                out.append(t)        # operator, literal axiom, or a factor/divisor
        return " ".join(out)
    if kind == "rup" or kind == "u":
        if " ; " in line:
            constraint, hints = line.split(" ; ", 1)
            return rename(constraint, lit) + " ; " + " ".join(rid(t) if t.isdigit() else t for t in hints.split())
        return rename(line, lit)
    if kind == "del" and toks[1] == "id":
        return "del id " + " ".join(rid(t) for t in toks[2:] if t)
    if kind == "conclusion" and toks[1] == "UNSAT":
        return f"conclusion UNSAT : {rid(toks[-1])}"
    if kind in ("output", "end", "*", "") or line.startswith("%"):
        return line
    raise RuntimeError(f"cannot renumber proof line: {line[:80]}")


def rename(text, lit):
    return " ".join(lit(t) if t.lstrip("~").startswith("x") else t for t in text.split(" "))


def check(folder, veripb):
    """Runs VeriPB; returns (ok, output, seconds). ok only if VeriPB exits 0
    and states it verified unsatisfiability."""
    t = time.perf_counter()
    p = subprocess.run([veripb, os.path.join(folder, "instance.opb"), os.path.join(folder, "proof.pbp")],
                       capture_output=True, text=True)
    output = (p.stdout + p.stderr).strip()
    if p.returncode < 0:
        raise Interrupted(f"VeriPB ended by signal {-p.returncode}")
    ok = p.returncode == 0 and re.search(r"^s VERIFIED UNSATISFIABLE$", output, re.M) is not None
    return ok, output, time.perf_counter() - t
