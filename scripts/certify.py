"""Certifies a claimed optimum for one slot, or says plainly that it cannot.

    .venv/bin/python -I scripts/certify.py data/history 474291516 25

Writes data/certs/<slot>/ (block.json, claim.json, partition.json,
instance.opb, solver-input.opb, proof.pbp, verify.log, summary.json), then
re-checks the folder with scripts/certify/verify.py and prints CERTIFIED or
FAILED with the checkers' own output. Method and trust: docs/certification.md.
Tools: scripts/certify/build_tools.sh (location: $CERTIFY_TOOLS).
"""
import argparse, hashlib, json, os, shutil, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "certify"))
import instance, lower, produce, verify  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("history")
    p.add_argument("slot", type=int)
    p.add_argument("opt", type=int)
    p.add_argument("--out", default="data/certs")
    p.add_argument("--seconds", type=float, default=600, help="RoundingSat time limit")
    p.add_argument("--search-seconds", type=float, default=120, help="CP-SAT time to find the partition")
    p.add_argument("--max-proof-gb", type=float, default=3, help="stop RoundingSat once its proof log is this big")
    p.add_argument("--workers", type=int, default=8, help="CP-SAT workers for the search")
    p.add_argument("--tools", default=verify.tools_dir())
    args = p.parse_args()

    started = time.perf_counter()
    folder = os.path.join(args.out, str(args.slot))
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    os.makedirs(folder)
    block = os.path.join(folder, "block.json")
    shutil.copyfile(os.path.join(args.history, f"{args.slot}.json"), block)
    digest = hashlib.sha256(open(block, "rb").read()).hexdigest()
    json.dump({"slot": args.slot, "opt": args.opt, "block_sha256": digest}, open(os.path.join(folder, "claim.json"), "w"), indent=1)
    inst = instance.read(block)
    summary = {"slot": args.slot, "opt": args.opt, "transactions": len(inst["edges"]),
               "accounts": len(inst["accounts"]), "cap": inst["cap"]}
    print(f"slot {args.slot}: {len(inst['edges'])} transactions, {len(inst['accounts'])} accounts, cap {inst['cap']}; claim: optimum {args.opt}")

    # Upper half: any partition, found by untrusted solvers.
    t = time.perf_counter()
    found, info = produce.best_partition(inst, args.search_seconds, args.workers)
    if found is None or found[1] > args.opt:
        # CP-SAT's portfolio depends on the worker count; a weaker search can
        # stop above an optimum the benchmark run did reach. Try once harder
        # before letting the upper half fail.
        print(f"search: first try found {found and found[1]}, above the claim; retrying with more time and workers", flush=True)
        again, info2 = produce.best_partition(inst, 2 * args.search_seconds, max(8, 2 * args.workers))
        if again is not None and (found is None or again[1] < found[1]):
            found, info = again, {**info2, "retried": True}
    summary["search"] = {**info, "s": time.perf_counter() - t}
    if found:
        threads, cut, loads = found
        json.dump({"slot": args.slot, "k": instance.K, "threads": threads},
                  open(os.path.join(folder, "partition.json"), "w"))
        summary["search"]["best_cut"] = cut
        print(f"search: best balanced partition found cuts {cut} (loads {loads}) in {summary['search']['s']:.1f}s")
    else:
        print("search: no balanced partition found")

    # Lower half: UNSAT proof for 'cut <= opt-1'.
    if args.opt > 0:
        r = lower.prove(block, args.opt - 1, folder, args.tools, args.seconds, int(args.max_proof_gb * 1e9))
        summary["prove"] = r
        rel = r.get("relaxation", {})
        print(f"prove: RoundingSat on 'cut <= {args.opt - 1}' (relaxation shown to the solver: "
              f"{rel.get('accounts')} accounts, {rel.get('transactions')} transactions, "
              f"{r.get('solver_constraints')} of {r.get('instance_constraints')} constraints): "
              f"{r['answer']} in {r['solve_s']:.2f}s")
        if r["answer"] == "TOO_BIG":
            print(f"prove: stopped, proof log passed {args.max_proof_gb} GB; the lower half is not certified")
        if r["answer"] == "TIMEOUT":
            print(f"prove: no answer within {args.seconds:.0f}s; the lower half is not certified")
        elif r["answer"] == "SATISFIABLE":
            print("prove: the relaxation the solver sees has a solution with that cut, so there is no proof "
                  "for this claim (if the original slot has none either, the relaxation is too weak; see docs/certification.md)")

    # Re-check everything from the files, as a reader would.
    print("\n=== verify (scripts/certify/verify.py) ===")
    log_lines = []
    def log(s):
        print(s)
        log_lines.append(s)
    certified, timings = verify.verify(folder, args.tools, log)
    summary.update({"certified": certified, "verify": timings, "total_s": time.perf_counter() - started})
    sizes = {f: os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)}
    summary["bytes"] = sizes
    open(os.path.join(folder, "verify.log"), "w").write("\n".join(log_lines) + "\n")
    json.dump(summary, open(os.path.join(folder, "summary.json"), "w"), indent=1)
    print(f"\ntotal {summary['total_s']:.1f}s; proof {sizes.get('proof.pbp', 0) / 1e6:.1f} MB; wrote {folder}")
    return 0 if certified else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except lower.Interrupted as e:
        print(f"INTERRUPTED: {e}; no verdict")
        sys.exit(75)
