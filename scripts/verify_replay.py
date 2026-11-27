"""Independently checks replay schedules against the raw blocks.

For every block and thread count N in a results file with start times:
  - at most N transactions run at any moment;
  - two conflicting transactions (both write an account, or one writes and
    the other reads it) never overlap, and run in block order;
  - the reported makespan is the latest finish.
It also recomputes the block-order critical path from scratch (written
separately from the Rust code) and checks it matches.

Durations are compute units consumed, at least 1, as in the simulator.

    .venv/bin/python scripts/verify_replay.py data/month-locks data/results/agave-month.jsonl
    .venv/bin/python scripts/verify_replay.py data/month-locks data/results/replay-opt-n12-60s.jsonl --opt

With --opt it checks replay_opt.py output: 'ordered' schedules as above,
'reorder' schedules with conflicting transactions in either order but never
overlapping, and that no claimed makespan beats its lower bound.
"""
import collections, gzip, json, os, sys


def lines(path):
    return gzip.open(path, "rt") if path.endswith(".gz") else open(path)


def load(folder, slot):
    with open(os.path.join(folder, f"{slot}.json")) as f:
        return json.load(f)["txs"]


def critical_path(txs, dur):
    """Longest chain where each transaction waits for every earlier one it
    conflicts with."""
    touched = collections.defaultdict(list)  # account -> [(index, writes?)]
    finish = []
    for i, t in enumerate(txs):
        w, r = set(t["w"]), set(t["r"]) - set(t["w"])
        ready = 0
        for a in w | r:
            for j, wrote in touched[a]:
                if wrote or a in w:
                    ready = max(ready, finish[j])
        finish.append(ready + dur[i])
        for a in w:
            touched[a].append((i, True))
        for a in r:
            touched[a].append((i, False))
    return max(finish, default=0)


def check_reordered(txs, starts, n, makespan):
    dur = [max(t["cu"], 1) for t in txs]
    end = [s + d for s, d in zip(starts, dur)]
    events = sorted([(s, 1) for s in starts] + [(e, -1) for e in end], key=lambda x: (x[0], x[1]))
    live = peak = 0
    for _, d in events:
        live += d
        peak = max(peak, live)
    assert peak <= n, f"{peak} running on {n} threads"
    users = collections.defaultdict(lambda: ([], []))
    for i, t in enumerate(txs):
        w = set(t["w"])
        for a in w:
            users[a][0].append(i)
        for a in set(t["r"]) - w:
            users[a][1].append(i)
    for a, (writers, readers) in users.items():
        for x in writers:
            for y in writers + readers:
                if x != y:
                    assert end[x] <= starts[y] or end[y] <= starts[x], f"txs {x},{y} overlap on {a}"
    assert max(end) == makespan, f"makespan {makespan} != {max(end)}"


def check(txs, starts, n, makespan):
    dur = [max(t["cu"], 1) for t in txs]
    end = [s + d for s, d in zip(starts, dur)]
    events = sorted([(s, 1) for s in starts] + [(e, -1) for e in end], key=lambda x: (x[0], x[1]))
    live = peak = 0
    for _, d in events:
        live += d
        peak = max(peak, live)
    assert peak <= n, f"{peak} running on {n} threads"
    touched = collections.defaultdict(list)
    for i, t in enumerate(txs):
        w, r = set(t["w"]), set(t["r"]) - set(t["w"])
        for a in w | r:
            for j, wrote in touched[a]:
                if wrote or a in w:
                    assert starts[i] >= end[j], f"tx {i} starts before conflicting tx {j} ends ({a})"
        for a in w:
            touched[a].append((i, True))
        for a in r:
            touched[a].append((i, False))
    assert max(end) == makespan, f"makespan {makespan} != {max(end)}"
    return dur


def main_opt(folder, results):
    rows = 0
    for line in lines(results):
        r = json.loads(line)
        txs = load(folder, r["slot"])
        n = r["threads"]
        o, q = r["ordered"], r["reorder"]
        check(txs, o["starts"], n, o["makespan"])
        check_reordered(txs, q["starts"], n, q["makespan"])
        assert o["lb"] <= o["makespan"] and q["lb"] <= q["makespan"]
        assert q["makespan"] <= o["makespan"] <= r["agave"], "reordering can only help; optimum <= Agave"
        rows += 1
    print(f"OK: {rows} blocks, every ordered and reordered schedule valid")


def main(folder, results):
    blocks = 0
    for line in lines(results):
        r = json.loads(line)
        txs = load(folder, r["slot"])
        assert len(txs) == r["txs"]
        for n, starts in r["starts"].items():
            dur = check(txs, starts, int(n), r["agave"][n])
        cp = critical_path(txs, dur)
        assert cp == r["critical_path"], f"slot {r['slot']}: critical path {cp} != {r['critical_path']}"
        blocks += 1
    print(f"OK: {blocks} blocks, every schedule valid and every critical path matches")


if "--opt" in sys.argv:
    main_opt(sys.argv[1], sys.argv[2])
else:
    main(sys.argv[1], sys.argv[2])
