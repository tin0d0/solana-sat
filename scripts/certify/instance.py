"""The problem, read straight from a raw block file, with no project code.

This file is the whole definition a certificate is checked against, and it
is deliberately written without importing bounds.py, so an auditor needs to
read only this and opb.py (or cnf.py) to trust the instance.

Block file: {"slot": S, "txs": [[account, ...], ...]}, each inner list the
writable accounts of one transaction, the first one being its payer.

  transactions  each list with duplicates removed (first occurrence kept,
                order kept); lists that end up empty are skipped
  vertices      every distinct account, numbered by first appearance
  weight(v)     number of transactions whose first account is v
  load(k)       sum of weight(v) over vertices on thread k
                (= number of transactions whose payer is on thread k)
  cap           ceil(m * 11 / 40), m = number of transactions, i.e.
                ceil(m / K * (1 + EPS)) with K = 4, EPS = 1/10, in exact
                integer arithmetic
  cut(tx)       1 if the transaction's accounts are not all on one thread
  balanced      every thread's load <= cap
"""
import json

K = 4
EPS_NUM, EPS_DEN = 1, 10


def read(path):
    with open(path) as f:
        raw = json.load(f)
    txs = []
    for writes in raw["txs"]:
        seen = []
        for a in writes:
            if not isinstance(a, str):
                raise ValueError(f"account is not a string: {a!r}")
            if a not in seen:
                seen.append(a)
        if seen:
            txs.append(seen)
    accounts, index = [], {}
    for tx in txs:
        for a in tx:
            if a not in index:
                index[a] = len(accounts)
                accounts.append(a)
    edges = [[index[a] for a in tx] for tx in txs]
    weights = [0] * len(accounts)
    for e in edges:
        weights[e[0]] += 1
    return {"slot": raw.get("slot"), "accounts": accounts, "edges": edges,
            "weights": weights, "cap": cap(len(edges))}


def cap(m):
    num = m * (EPS_DEN + EPS_NUM)
    den = K * EPS_DEN
    return -(-num // den)  # exact ceiling
