# Live wire contract

The solver serves a websocket at `ws://127.0.0.1:8820/live` and plain HTTP on
the same port. Every message is one JSON object with a `type`.

## `hello` — sent once on connect

```json
{
  "type": "hello",
  "config": { "threads": 4, "window": 4, "budget_ms": 300, "epsilon": 0.1 },
  "history": [ /* the last ≤ 300 `slot` messages, oldest first */ ]
}
```

## `slot` — one per solved Solana slot (~2.5/s, may skip slots under load)

```json
{
  "type": "slot",
  "slot": 474288804,
  "at": 1764170000000,          // unix ms when solving finished
  "txs": 549,                    // non-vote txs in this slot
  "window_txs": 2104,            // txs across the sliding window
  "accounts": 5821,              // writable accounts in the window
  "giant": 0.83,                 // largest conflict component / window_txs
  "carried": 0.71,               // share of window accounts already in the previous window
  "vars": 31022, "clauses": 98110,
  "cold": Run,
  "warm": Run
}
```

`Run`:

```json
{
  "best": 37,          // fewest split txs found within budget (null = no solution)
  "first_ms": 41.2,    // time to the first balanced solution
  "best_ms": 188.0,    // time to reach `best`
  "total_ms": 300.0,   // wall time spent (≤ budget unless proved early)
  "proved": false,     // true = `best` proved optimal (next bound was UNSAT)
  "steps": 6           // SAT calls made
}
```

Warm "wins" a slot when its `best` is lower, or equal and `best_ms` lower.

## `status` — every 5 s

```json
{ "type": "status", "rpc_slot": 474288900, "lag": 12, "solved": 1830, "skipped": 4, "warm_restarts": 1 }
```

## HTTP

- `GET /api/summary` → totals: slots, warm wins, ties, cold wins, median speedups.
- `GET /api/instances/<slot>.wcnf` → that slot's cold instance as weighted MaxSAT (WCNF, 2022 format: `h` hard clauses, soft clauses of weight 1, one per transaction, cost = split transactions), for the open dataset.
