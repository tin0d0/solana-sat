"""Re-checks a certificate folder from its files alone. This is what a
skeptical reader runs; it does not use any solver.

    python3 -I scripts/certify/verify.py data/certs/474291516

The folder holds block.json (the raw slot), claim.json ({"slot", "opt"}),
partition.json, instance.opb and proof.pbp. The claim 'the optimum is OPT' is
CERTIFIED iff
  upper  check_partition.py accepts partition.json as a balanced partition of
         block.json with cut exactly OPT, and
  lower  instance.opb is byte-identical to the instance rebuilt here from
         block.json for 'weighted cut <= OPT-1', and VeriPB verifies that
         proof.pbp derives a contradiction from it.
(OPT = 0 needs no lower half.)
"""
import hashlib, json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lower  # noqa: E402


def tools_dir():
    return os.environ.get("CERTIFY_TOOLS", os.path.expanduser("~/.cache/certify-tools"))


def verify(folder, tools=None, log=print):
    tools = tools or tools_dir()
    claim = json.load(open(os.path.join(folder, "claim.json")))
    opt, block = claim["opt"], os.path.join(folder, "block.json")
    digest = hashlib.sha256(open(block, "rb").read()).hexdigest()
    log(f"claim: slot {claim['slot']} has minimum cut {opt}; block.json sha256 {digest}")
    if digest != claim.get("block_sha256"):
        log("FAILED: block.json does not match the hash in claim.json")
        return False, {}
    timings, ok_upper, ok_lower = {}, False, False

    log("\n[upper] scripts/certify/check_partition.py")
    part = os.path.join(folder, "partition.json")
    t = time.perf_counter()
    if os.path.exists(part):
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "check_partition.py"), block, part, str(opt)],
                           capture_output=True, text=True)
        log((p.stdout + p.stderr).strip())
        ok_upper = p.returncode == 0
    else:
        log("REJECTED: no partition.json (no balanced partition with the claimed cut was found)")
    timings["check_partition_s"] = time.perf_counter() - t

    log(f"\n[lower] no balanced partition with cut <= {opt - 1}")
    if opt == 0:
        log("trivial: a cut is never negative")
        ok_lower = True
    elif not os.path.exists(os.path.join(folder, "proof.pbp")):
        log("REJECTED: no proof.pbp")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            rebuilt = os.path.join(tmp, "instance.opb")
            lower.make_instance(block, opt - 1, rebuilt)
            same = open(rebuilt, "rb").read() == open(os.path.join(folder, "instance.opb"), "rb").read()
        log(f"instance.opb {'matches' if same else 'DOES NOT MATCH'} the instance rebuilt from block.json")
        if same:
            veripb = os.path.join(tools, "bin", "veripb")
            ok, output, secs = lower.check(folder, veripb)
            timings["veripb_s"] = secs
            log(f"$ veripb instance.opb proof.pbp   ({secs:.2f}s)\n{output}")
            ok_lower = ok
            v2 = os.path.join(tools, "venv2", "bin", "veripb")
            if ok and os.path.exists(v2):  # second, independent implementation
                ok2, output2, secs2 = lower.check(folder, v2)
                timings["veripb2_s"] = secs2
                log(f"$ veripb(2.1) instance.opb proof.pbp   ({secs2:.2f}s)\n{output2}")
                ok_lower = ok and ok2
    certified = ok_upper and ok_lower
    log(f"\nupper {'OK' if ok_upper else 'FAILED'}, lower {'OK' if ok_lower else 'FAILED'}")
    log(f"{'CERTIFIED' if certified else 'FAILED'}: slot {claim['slot']} optimum = {opt}")
    return certified, timings


if __name__ == "__main__":
    sys.exit(0 if verify(sys.argv[1])[0] else 1)
