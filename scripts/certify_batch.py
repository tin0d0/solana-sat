"""Certifies every proved optimum in a CP-SAT results file.

    .venv/bin/python -I scripts/certify_batch.py data/results/cpsat-month-w1-120s.jsonl data/month \
        --out data/results/certs-month-w1.jsonl --jobs 8

For each row with optimal=true, runs scripts/certify.py <history> <window_slots[0]> <best>
in its own process (at most --jobs at once, each killed after --timeout
seconds) and keeps going past failures. Writes one JSON line per slot:
slot, opt, status (CERTIFIED / FAILED / TIMEOUT), seconds, proof_mb, plus the
reason for anything not certified. Once both VeriPB checkers have accepted a
proof, proof.pbp is deleted (instance, partition, logs and summary are kept).
"""
import argparse, json, os, shutil, signal, statistics, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNING, LOCK, STOPPING = set(), threading.Lock(), threading.Event()


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def kill_all(*_):
    STOPPING.set()
    with LOCK:
        for pid in list(RUNNING):
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    os._exit(130)


def run(row, args):
    slot, opt = row["window_slots"][0], row["best"]
    folder = os.path.join(args.certs, str(slot))
    os.makedirs(args.certs, exist_ok=True)
    log_path = os.path.join(args.certs, f"{slot}.log")
    if STOPPING.is_set():
        return None
    if free_gb(args.certs) < args.min_free_gb:  # proofs are GBs; never fill the disk
        STOPPING.set()
        print(f"free disk {free_gb(args.certs):.1f} GB < {args.min_free_gb} GB: stopping the batch", flush=True)
        return None
    started = time.perf_counter()
    cmd = [sys.executable, "-I", "-u", os.path.join(HERE, "certify.py"), args.history, str(slot), str(opt),
           "--out", args.certs, "--workers", str(args.workers),
           "--search-seconds", str(args.search_seconds), "--seconds", str(args.timeout - args.search_seconds - 60),
           "--max-proof-gb", str(args.max_proof_gb)]
    with open(log_path, "w") as log:
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        with LOCK:
            RUNNING.add(p.pid)
        try:
            code = p.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            code = None
        with LOCK:
            RUNNING.discard(p.pid)
    seconds = time.perf_counter() - started
    out = {"slot": slot, "opt": opt, "txs": row.get("txs"), "seconds": round(seconds, 1)}
    summary_path = os.path.join(folder, "summary.json")
    summary = json.load(open(summary_path)) if os.path.exists(summary_path) else {}
    proof = os.path.join(folder, "proof.pbp")
    out["proof_mb"] = round(os.path.getsize(proof) / 1e6, 1) if os.path.exists(proof) else 0.0
    prove = summary.get("prove", {})
    out["solve_s"] = round(prove["solve_s"], 2) if "solve_s" in prove else None
    if STOPPING.is_set() or (code is not None and (code < 0 or code == 75)):
        # killed from outside (signal, or the batch shutting down): says nothing
        # about the claim, so it is retried on --resume, never called FAILED
        out["status"], out["reason"] = "INTERRUPTED", ("a tool was killed from outside" if code == 75 else f"ended by signal {-code if code else '?'}")
    elif code is None:
        out["status"], out["reason"] = "TIMEOUT", f"killed after {args.timeout}s"
    elif prove.get("answer") == "TIMEOUT":
        out["status"], out["reason"] = "TIMEOUT", "RoundingSat gave no answer in time"
    elif prove.get("answer") == "TOO_BIG":
        out["status"], out["reason"] = "TOOBIG", f"proof log passed {args.max_proof_gb} GB after {prove['solve_s']:.0f}s"
    elif code == 0 and summary.get("certified"):
        out["status"] = "CERTIFIED"
        both = "veripb_s" in summary["verify"] and "veripb2_s" in summary["verify"]
        if out["opt"] == 0 or (both and os.path.exists(proof)):
            if os.path.exists(proof):
                os.remove(proof)
            out["proof_deleted"] = True
    else:
        out["status"] = "FAILED"
        tail = [l for l in open(log_path).read().splitlines() if l.startswith(("REJECTED", "prove:", "search:", "Traceback", "Error"))]
        out["reason"] = " | ".join(tail)[-400:]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("results")
    p.add_argument("history")
    p.add_argument("--out", default="data/results/certs-month-w1.jsonl")
    p.add_argument("--certs", default="data/certs")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--min-free-gb", type=float, default=20, help="wait before starting a slot while free disk is below this")
    p.add_argument("--max-proof-gb", type=float, default=3)
    p.add_argument("--resume", action="store_true", help="keep CERTIFIED rows already in --out, redo the rest")
    p.add_argument("--workers", type=int, default=4, help="CP-SAT workers per slot")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--search-seconds", type=int, default=120)
    args = p.parse_args()

    rows = [json.loads(l) for l in open(args.results)]
    rows = [r for r in rows if r.get("optimal")]
    done = []
    if args.resume and os.path.exists(args.out):
        done = [r for r in map(json.loads, open(args.out)) if r["status"] == "CERTIFIED"]
    have = {r["slot"] for r in done}
    todo = [r for r in rows if r["window_slots"][0] not in have]
    print(f"{len(rows)} proved optima, {len(done)} already certified, {len(todo)} to run, {args.jobs} at a time", flush=True)
    signal.signal(signal.SIGTERM, kill_all)
    signal.signal(signal.SIGINT, kill_all)
    with ThreadPoolExecutor(args.jobs) as pool, open(args.out, "w") as f:
        for r in done:
            f.write(json.dumps(r) + "\n")
        f.flush()
        futures = [pool.submit(run, r, args) for r in todo]
        for fut in as_completed(futures):
            r = fut.result()
            if r is None:
                continue  # not started (batch stopping)
            done.append(r)
            f.write(json.dumps(r) + "\n"); f.flush()
            print(f"[{len(done)}/{len(rows)}] slot {r['slot']} opt {r['opt']}: {r['status']} "
                  f"{r['seconds']:.0f}s proof {r['proof_mb']} MB {r.get('reason', '')}", flush=True)

    counts = {s: sum(r["status"] == s for r in done) for s in ("CERTIFIED", "FAILED", "TIMEOUT", "TOOBIG", "INTERRUPTED")}
    secs = sorted(r["seconds"] for r in done)
    print(f"\n{counts}, total {sum(counts.values())} of {len(rows)}; not run: {len(rows) - len(done)}")
    if secs:
        q = statistics.quantiles(secs, n=10) if len(secs) > 1 else secs
        print(f"seconds: min {secs[0]:.0f}, median {statistics.median(secs):.0f}, p90 {q[-1]:.0f}, max {secs[-1]:.0f}")
        big = max(done, key=lambda r: r["proof_mb"])
        print(f"largest proof: slot {big['slot']} ({big['proof_mb']} MB, opt {big['opt']})")
    return 0 if counts["CERTIFIED"] == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
