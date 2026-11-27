"""Shows the checkers are not rubber stamps: copies a CERTIFIED folder, breaks
one thing at a time, and expects verify.py to say FAILED each time.

    python3 -I scripts/certify/tamper_test.py data/certs/474291516
"""
import json, os, re, shutil, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verify  # noqa: E402


def edit(path, fn):
    with open(path) as f:
        text = f.read()
    new = fn(text)
    assert new != text, f"tamper did not change {path}"
    with open(path, "w") as f:
        f.write(new)


def wrong_witness(text):
    # the first red step derives 'v0 not on thread 3' with the swap of threads
    # 2 and 3; give it the third step's witness (swap of threads 0 and 1), a
    # real symmetry that does not move v0 off thread 3
    reds = re.findall(r"^red .*$", text, re.M)
    head = reds[0].split(" ; ", 1)[0]
    return text.replace(reds[0], head + " ; " + reds[2].split(" ; ", 1)[1], 1)


def drop_step(text):
    lines = text.split("\n")
    ps = [i for i, l in enumerate(lines) if l.startswith("p ")]
    del lines[ps[len(ps) // 2]]
    return "\n".join(lines)


def tighter_bound(text):  # proof against an instance with a weaker claim: cut <= opt-1 becomes <= opt
    m = re.search(r">= -(\d+) ;\n$", text)
    return text[: m.start()] + f">= -{int(m.group(1)) + 1} ;\n"


def move_account(text):
    p = json.loads(text)
    a = next(iter(p["threads"]))
    p["threads"][a] = (p["threads"][a] + 1) % 4
    return json.dumps(p)


def claim_minus_one(text):
    c = json.loads(text)
    c["opt"] -= 1
    return json.dumps(c)


CASES = [
    ("red step with a wrong witness", "proof.pbp", wrong_witness),
    ("one cutting-planes step deleted", "proof.pbp", drop_step),
    ("instance.opb bound loosened by one", "instance.opb", tighter_bound),
    ("one account moved to another thread", "partition.json", move_account),
    ("claim lowered by one", "claim.json", claim_minus_one),
]


def main(folder):
    bad = 0
    for name, file, fn in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, "cert")
            shutil.copytree(folder, copy)
            edit(os.path.join(copy, file), fn)
            out = []
            ok, _ = verify.verify(copy, log=out.append)
            lines = [l for chunk in out for l in chunk.split("\n")]
            reason = next((l for l in lines if l.startswith(("REJECTED", "instance.opb DOES", "Error", "s ", "ERROR"))
                           and "VERIFIED UNSAT" not in l), lines[-1])
            print(f"{'BAD: accepted' if ok else 'ok: rejected'}  {name}  ({reason.strip()[:110]})")
            bad += ok
    print("all tampered certificates rejected" if not bad else f"{bad} tampered certificates ACCEPTED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
