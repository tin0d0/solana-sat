"""Independent checker for the upper half of a certificate: a partition of the
original slot that is balanced and cuts exactly the claimed number of
transactions.

Reads only the raw block file and the partition file; imports nothing from the
project (not even instance.py), so it is a second, separate reading of the
problem definition in docs/certification.md.

    python3 -I scripts/certify/check_partition.py data/history/474291516.json \
        data/certs/474291516/partition.json 25

partition.json: {"slot": S, "k": 4, "threads": {"<account>": <thread 0..3>, ...}}
naming every writable account of the block. Exit code 0 and 'VERIFIED' iff
the partition is balanced and its cut equals the claim.
"""
import json, sys


def main(block_path, partition_path, claim):
    block = json.load(open(block_path))
    part = json.load(open(partition_path))
    k = part["k"]
    if k != 4:
        return fail(f"partition is {k}-way, the problem is 4-way")
    if part.get("slot") != block.get("slot"):
        return fail(f"partition is for slot {part.get('slot')}, block is {block.get('slot')}")
    threads = part["threads"]
    txs = []
    for writes in block["txs"]:
        tx = list(dict.fromkeys(writes))  # dedupe, keep order
        if tx:
            txs.append(tx)
    accounts = {a for tx in txs for a in tx}
    missing = accounts - threads.keys()
    if missing:
        return fail(f"{len(missing)} accounts have no thread, e.g. {sorted(missing)[0]}")
    for a in accounts:
        t = threads[a]
        if type(t) is not int or not 0 <= t < k:
            return fail(f"account {a} on invalid thread {t!r}")
    m = len(txs)
    cap = (m * 11 + 39) // 40  # ceil(m / 4 * 1.1), exactly
    loads = [0] * k
    for tx in txs:
        loads[threads[tx[0]]] += 1  # a transaction loads its payer's thread
    cut = sum(1 for tx in txs if len({threads[a] for a in tx}) > 1)
    print(f"transactions {m}, accounts {len(accounts)}, cap {cap}, loads {loads}, cut {cut}")
    if max(loads) > cap:
        return fail(f"unbalanced: max load {max(loads)} > cap {cap}")
    if cut != claim:
        return fail(f"cut {cut} != claimed {claim}")
    print(f"VERIFIED: balanced 4-way partition with cut {cut}")
    return 0


def fail(msg):
    print(f"REJECTED: {msg}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
