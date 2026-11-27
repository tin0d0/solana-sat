# solana-sat

Solana produces a fresh, real, structured optimization problem every 400 ms.
This repository turns those blocks into SAT/MaxSAT and scheduling benchmarks,
then solves them to proven optimality where possible and checks every claim
with independent code.

It has two parts:

1. **Partitioning benchmarks (MaxSAT).** Split a block's writable accounts
   across 4 threads, keeping each thread's load within 10% of an even share,
   so that as few transactions as possible span threads. This is balanced
   hypergraph partitioning, which is NP-hard. On real blocks most transactions
   sit in one giant conflict component, so the problem doesn't decompose.
2. **Replay scheduling.** Replay each block through Agave's actual
   unified-scheduler logic (`solana-unified-scheduler-logic` 4.4.0, the version
   mainnet runs). Compare it with the provably optimal replay of the same
   block, both as ordered and with the transactions reordered.

All data comes from public RPC (`getBlock`).

## Results

The data is 400 mainnet blocks: 100 runs of 4 consecutive slots, sampled
across 30 days, 147,311 transactions in total.

### Partitioning (MaxSAT / CP-SAT vs Mt-KaHyPar)

| Window | Instances | Proved optimal | Mt-KaHyPar matched the optimum | Solver beat Mt-KaHyPar |
|---|---|---|---|---|
| 1 slot | 100 | 60 | 27 | 69 |
| 2 slots | 100 | 35 | 14 | 76 |
| 4 slots | 100 | 16 | 7 | 73 |

- **Certification.** 46 of the 60 single-slot optima are certified by VeriPB
  proofs on the original, unreduced problem. Every proof is checked by both
  VeriPB 3.0.2 and VeriPB 2.1. The other 14 were not confirmed: 13 proofs
  exceeded the 3 GB cap and 1 timed out. None failed. See
  [docs/certification.md](docs/certification.md).
- **Open instances.** Every unsolved instance ships with its best known cost
  and best proven lower bound. Those are the open set to attack.

### Replay scheduling (Agave vs proven optimum)

Durations are compute units consumed.

| Threads | Agave above optimum, as ordered (median) | As-ordered optima proved | Replay time saved by reordering (median) | Reordered optima proved |
|---|---|---|---|---|
| 8 | 3.6% | 398 / 400 | 37.1% | 114 / 400 |
| 12 | 1.1% | 400 / 400 | 36.3% | 136 / 400 |
| 16 | 0.2% | 400 / 400 | 35.4% | 140 / 400 |

- **As ordered,** Agave's replay scheduler is close to optimal.
- **The block order is the bottleneck.** As ordered, the longest chain of
  conflicting transactions holds a median 29% of a block's compute.
- **Reordering.** Where a reordered schedule is not proved optimal, it is
  within a median 4–8% of a proven floor, so the true saving is at least what
  is reported.

Prior work: Hay, Biton and Friedman,
[*Analyzing Solana's Blocks and Transactions*](https://arxiv.org/abs/2609.35171)
(2026), estimate 1.2–10× from colouring bounds that count transactions and
assume unlimited cores. The numbers here weight transactions by compute,
use real thread counts, and come from solved, verified schedules. See also
Anjana, Ravi and Herlihy, [arXiv:2505.05358](https://arxiv.org/abs/2505.05358),
and Karmegam, Kiffer and Fernández Anta, [arXiv:2602.03444](https://arxiv.org/abs/2602.03444).

**Caveats**

- Compute units stand in for wall time. Account loading, signature
  verification and caches are not modelled.
- The whole block is assumed available at time 0, the best case for the
  scheduler.
- Order inside a block decides economic outcomes. The reordering numbers say
  what a block's contents allow; they are not a proposal to reorder
  transactions.
- This covers replay only. What a leader saw before packing a block is not
  observable.

## Layout

| Path | What |
|---|---|
| `solver/` | Rust: follows Solana RPC, encodes each window, races incremental and fresh CaDiCaL solvers, serves `/live` |
| `web/` | Vite + React site that draws the live race |
| `replay/` | Rust: replays blocks through Agave's `solana-unified-scheduler-logic` 4.4.0 |
| `scripts/` | Recording, bounds, CP-SAT, decomposition, benchmark packaging, certification, replay optimisation and verification |
| `results/` | The raw results behind every number above (gzipped JSON lines) |
| `docs/` | Certification method; the live site's websocket/HTTP contract |

## Data

The benchmark instances and recorded blocks are too large for git. They are
attached to the GitHub release:

- `solana-partition-benchmark.tar.gz`: 300 instances in the MaxSAT Evaluation
  2022 WCNF format, unreduced and with no symmetry breaking. Also
  `instances.csv` (best known cost, lower bound, status) and `sequences.json`
  (1-, 2- and 4-slot windows that share a start, for incremental solving).
- `blocks.tar.gz`: the 400 recorded blocks. `month/` has writable accounts,
  for partitioning. `month-locks/` has full read/write locks and compute
  units, for replay.

To record a fresh sample yourself (it samples the 30 days before you run it, so the blocks will differ):

```bash
python3 scripts/record_history.py data/month 100 --spread-days 30 --run 4   # writable accounts
python3 scripts/record_full.py data/month data/month-locks              # locks + compute units
```

## Reproduce

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Partitioning: CP-SAT optima and bounds, decomposition bounds, the benchmark family
.venv/bin/python scripts/cpsat.py --help
.venv/bin/python scripts/decompose.py --help
.venv/bin/python scripts/benchmark.py data/month results/cpsat-month-w1-120s.jsonl ... --out data/benchmark

# Certification (builds RoundingSat and VeriPB at pinned commits)
scripts/certify/build_tools.sh
.venv/bin/python scripts/certify_batch.py --help

# Replay: Agave's scheduler, then optimal schedules, then the independent checker
(cd replay && cargo run --release -- ../data/month-locks --threads 4,8,12,16 --starts) > data/agave-month.jsonl
.venv/bin/python scripts/replay_opt.py data/month-locks data/agave-month.jsonl --threads 12 --seconds 60
.venv/bin/python scripts/verify_replay.py data/month-locks data/agave-month.jsonl
.venv/bin/python scripts/verify_replay.py data/month-locks data/results/replay-opt-n12-60s.jsonl --opt
```

To check the published schedules, point the checker at the gzipped file: `scripts/verify_replay.py data/month-locks results/replay-opt-n12-60s.jsonl.gz --opt`.

`verify_replay.py` is written separately from the simulator and the
optimiser. It checks thread limits, lock conflicts and block order against
the raw blocks, and recomputes the critical path.

## Live race

```bash
cd solver && SOLANA_RPC=https://... cargo run --release   # needs an RPC that allows getBlock at ~3/s
pnpm --dir web install && pnpm --dir web dev
```

## License

MIT
