"""Refetches recorded slots with full transaction details, keeping what replay
scheduling needs: every transaction in block order with its write locks,
read locks, compute units consumed, and whether it failed (failed
transactions still lock accounts and burn compute).

    python3 scripts/record_full.py data/month data/month-full

Output per slot: {"slot", "txs": [{"w": [...], "r": [...], "cu": int,
"cost": int|None, "err": bool}]}. Vote transactions are kept and marked
"vote": true, since replay executes them too.
"""
import json, os, sys, time, urllib.error, urllib.request

RPC = os.environ.get("SOLANA_RPC", "https://api.mainnet-beta.solana.com")
VOTE = "Vote111111111111111111111111111111111111111"
UPGRADEABLE_LOADER = "BPFLoaderUpgradeab1e11111111111111111111111"
# Exported from agave-reserved-account-keys 4.4.0 (replay/src/bin/reserved_keys.rs).
with open(os.path.join(os.path.dirname(__file__), "reserved_keys.txt")) as f:
    RESERVED = {line.strip() for line in f if line.strip()}


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, body, {"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def locks(tx):
    """Writable and read-only accounts as the runtime locks them (Agave 4.4):
    writable per the message header and lookup tables, then demoted to
    read-only if the key is reserved, or if it is invoked as a program and
    the upgradeable loader is not among the transaction's keys."""
    msg = tx["transaction"]["message"]
    keys = msg["accountKeys"]
    h = msg["header"]
    signed, ro_signed, ro_unsigned = h["numRequiredSignatures"], h["numReadonlySignedAccounts"], h["numReadonlyUnsignedAccounts"]
    loaded = tx["meta"].get("loadedAddresses") or {}
    all_keys = keys + loaded.get("writable", []) + loaded.get("readonly", [])
    invoked = {ix["programIdIndex"] for ix in msg["instructions"]}
    loader_present = UPGRADEABLE_LOADER in all_keys
    w, r = [], []

    def place(i, k, writable):
        demote = k in RESERVED or (i in invoked and not loader_present)
        (w if writable and not demote else r).append(k)

    for i, k in enumerate(keys):
        if i < signed:
            place(i, k, i < signed - ro_signed)
        else:
            place(i, k, i < len(keys) - ro_unsigned)
    base = len(keys)
    for j, k in enumerate(loaded.get("writable", [])):
        place(base + j, k, True)
    for k in loaded.get("readonly", []):
        r.append(k)
    return w, r


def fetch(slot):
    while True:
        try:
            res = rpc("getBlock", [slot, {"encoding": "json", "transactionDetails": "full",
                      "maxSupportedTransactionVersion": 1, "rewards": False, "commitment": "finalized"}])
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(5); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5); continue
        if "error" in res:
            return None
        out = []
        for tx in res["result"]["transactions"]:
            w, r = locks(tx)
            m = tx["meta"]
            out.append({"w": w, "r": r, "cu": m.get("computeUnitsConsumed") or 0,
                        "cost": m.get("costUnits"), "err": m.get("err") is not None,
                        "vote": VOTE in r or VOTE in w})
        return out


def main(source, out):
    os.makedirs(out, exist_ok=True)
    slots = sorted(int(f[:-5]) for f in os.listdir(source) if f.endswith(".json"))
    for n, slot in enumerate(slots):
        path = os.path.join(out, f"{slot}.json")
        if os.path.exists(path):
            continue
        txs = fetch(slot)
        if txs is None:
            print(f"{n + 1}/{len(slots)} slot {slot} missing", flush=True)
            continue
        with open(path + ".tmp", "w") as f:
            json.dump({"slot": slot, "txs": txs}, f)
        os.replace(path + ".tmp", path)
        print(f"{n + 1}/{len(slots)} slot {slot} txs {len(txs)} cu {sum(t['cu'] for t in txs)}", flush=True)
        time.sleep(2)


main(sys.argv[1], sys.argv[2])
