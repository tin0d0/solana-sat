"""Records consecutive past Solana blocks slowly from a rate-limited RPC, in
the solver's replay format, so there is real data to benchmark offline.

    python3 scripts/record_history.py data/history 300
    python3 scripts/record_history.py data/month 150 --spread-days 30 --run 2

With --spread-days, records `count` runs of `--run` consecutive blocks each,
starting at random slots spread evenly over the last N days (seeded, so the
sample is reproducible).
"""
import json, os, sys, time, urllib.error, urllib.request

RPC = os.environ.get("SOLANA_RPC", "https://api.mainnet-beta.solana.com")
VOTE = "Vote111111111111111111111111111111111111111"

def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, body, {"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))

def fetch(slot):
    """The block's non-vote writable sets, or None for a skipped slot."""
    while True:
        try:
            r = rpc("getBlock", [slot, {"encoding": "json", "transactionDetails": "accounts",
                    "maxSupportedTransactionVersion": 1, "rewards": False, "commitment": "finalized"}])
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(5); continue
            raise
        if "error" in r:
            return None
        txs = []
        for t in r["result"]["transactions"]:
            keys = t["transaction"]["accountKeys"]
            if any(k["pubkey"] == VOTE for k in keys):
                continue
            w = [k["pubkey"] for k in keys if k["writable"]]
            if w:
                txs.append(w)
        return txs


def spread(out, count, days, run):
    import random
    os.makedirs(out, exist_ok=True)
    tip = rpc("getSlot", [{"commitment": "finalized"}])["result"]
    span = int(days * 86400 / 0.4)
    rng = random.Random(20261126)
    starts = sorted(tip - span + i * span // count + rng.randrange(span // count) for i in range(count))
    for n, start in enumerate(starts):
        slot, got = start, []
        while len(got) < run:  # consecutive produced blocks, skipping empty slots
            txs = fetch(slot)
            if txs is None:
                if got:  # a gap breaks the run; start over after it
                    got = []
                slot += 1; continue
            got.append((slot, txs)); slot += 1
            time.sleep(2)
        for s, txs in got:
            with open(os.path.join(out, f"{s}.json"), "w") as f:
                json.dump({"slot": s, "txs": txs}, f)
        print(f"{n + 1}/{count} run at {got[0][0]} ({len(got[0][1])} txs)", flush=True)


def main(out, count):
    os.makedirs(out, exist_ok=True)
    start = rpc("getSlot", [{"commitment": "finalized"}])["result"] - count - 50
    slot, saved, wait = start, 0, 2.0
    while saved < count:
        path = os.path.join(out, f"{slot}.json")
        if os.path.exists(path):
            slot, saved = slot + 1, saved + 1
            continue
        try:
            r = rpc("getBlock", [slot, {"encoding": "json", "transactionDetails": "accounts",
                    "maxSupportedTransactionVersion": 1, "rewards": False, "commitment": "finalized"}])
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(wait * 1.5, 30); time.sleep(wait); continue
            raise
        if "error" in r:
            slot += 1; continue  # skipped slot
        txs = []
        for t in r["result"]["transactions"]:
            keys = t["transaction"]["accountKeys"]
            if any(k["pubkey"] == VOTE for k in keys):
                continue
            w = [k["pubkey"] for k in keys if k["writable"]]
            if w:
                txs.append(w)
        with open(path, "w") as f:
            json.dump({"slot": slot, "txs": txs}, f)
        slot, saved, wait = slot + 1, saved + 1, max(2.0, wait * 0.9)
        print(f"{saved}/{count} slot {slot - 1} txs {len(txs)}", flush=True)
        time.sleep(wait)

if "--spread-days" in sys.argv:
    a = sys.argv
    spread(a[1], int(a[2]), float(a[a.index("--spread-days") + 1]),
           int(a[a.index("--run") + 1]) if "--run" in a else 2)
else:
    main(sys.argv[1], int(sys.argv[2]))
