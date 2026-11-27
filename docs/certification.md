# Certified optima

When we say a slot's minimum cut is OPT, we back that with a certificate
anyone can check without trusting our solvers. A certificate has two
halves:

- **upper**: a balanced 4-way partition of the slot that cuts exactly OPT
  transactions. A short standalone script checks it against the raw block.
- **lower**: a proof that no balanced partition cuts OPT−1 or fewer. This is a
  pseudo-Boolean (cutting-planes) proof that the decision instance
  "cut ≤ OPT−1" for the **original** slot is unsatisfiable, checked by
  [VeriPB](https://gitlab.com/MIAOresearch/software/VeriPB).

No reductions, symmetry breaking or solver claims have to be taken on trust.
The solver works on a smaller relaxation, but every step that links that
relaxation back to the original instance is written into the proof, and
VeriPB checks those steps too (see [The lower half](#the-lower-half)).

## The problem, exactly

Both checkers read the raw block file `{"slot": S, "txs": [[account, ...], ...]}`.
Each inner list holds the writable accounts of one transaction, and the first
account is the payer. They read it like this:

| term | definition |
| --- | --- |
| transactions | each list with duplicate accounts removed (first occurrence and order kept); lists that end up empty are skipped. *m* = how many remain |
| accounts | every distinct account in them |
| weight(v) | number of transactions whose payer is v |
| load(k) | sum of weight(v) over the accounts on thread k, i.e. the number of transactions whose payer is on k |
| cap | ⌈11·m / 40⌉ = ⌈m/4 · 1.1⌉, computed in exact integer arithmetic |
| balanced | load(k) ≤ cap for each of the 4 threads |
| cut | number of transactions whose accounts are not all on one thread |

This is the same problem `scripts/bounds.py` solves. `bounds.cap` agrees with it for every m checked (1..20000) since commit
757af5e. Before that it used floats and gave 111 for m = 400.

## Running it

```bash
scripts/certify/build_tools.sh                  # once; CERTIFY_VERIPB2=1 adds the second checker
.venv/bin/python -I scripts/certify.py data/history 474291516 25
.venv/bin/python -I scripts/certify/verify.py data/certs/474291516      # re-check a folder, no solver
.venv/bin/python -I scripts/certify/tamper_test.py data/certs/474291516 # break it 5 ways, expect FAILED
```

`certify.py <history> <slot> <opt>` writes `data/certs/<slot>/`, then runs
`verify.py` on that folder. It prints `CERTIFIED` or `FAILED` along with the
checkers' own output, and exits 0 only when the claim is certified. Options:
`--seconds` (RoundingSat limit, default 600), `--search-seconds` (CP-SAT
limit for finding the partition, default 120), `--out`, and `--tools`
(default `$CERTIFY_TOOLS` or `~/.cache/certify-tools`).

The certificate folder:

| file | role | trusted? |
| --- | --- | --- |
| `block.json` | the raw slot, copied from the history folder | it is the input; compare its sha256 with your own copy of the block |
| `claim.json` | slot, OPT, sha256 of `block.json` | — |
| `partition.json` | `{"slot", "k": 4, "threads": {account: thread}}` | no, it is checked |
| `instance.opb` | the decision instance "cut ≤ OPT−1" for the original slot | no: `verify.py` rebuilds it from `block.json` and compares the bytes |
| `proof.pbp` | VeriPB proof (format 2.0) that `instance.opb` is unsatisfiable | no, it is checked |
| `solver-input.opb` | what RoundingSat was actually given | no, kept for the record only |
| `verify.log`, `summary.json` | checker output, timings, sizes | — |

`data/` is gitignored, so certificates are not committed. Running
`certify.py` again recreates them.

## The upper half

`scripts/certify/produce.py` looks for a partition using the project's own
solvers: Mt-KaHyPar, then CP-SAT on the reduced instance, lifted back to the
original slot with `bounds.lift`. None of that is trusted.
`scripts/certify/check_partition.py` is the checker. It is about 60 lines,
imports nothing from the project, not even `instance.py`, so it is a second,
independent reading of the definition above. It accepts only when every
account has a thread in 0..3, every load is ≤ cap, and the cut equals the
claim exactly.

## The lower half

### The instance (`scripts/certify/instance.py`, `opb.py`)

Variables: `x(v,k)` means account v is on thread k. `c(e)` means
transaction e is allowed to be cut. Constraints:

1. `x(v,0)+x(v,1)+x(v,2)+x(v,3) ≥ 1` and `−x(v,0)−…−x(v,3) ≥ −1`: exactly one thread per account
2. `−Σ_v weight(v)·x(v,k) ≥ −cap` for each thread k
3. for each transaction e = (u, v₁, v₂, …), each i ≥ 1 and each k: `c(e) + ¬x(u,k) + x(vᵢ,k) ≥ 1`. If e is not cut, every account is on the payer u's thread
4. `−Σ_e c(e) ≥ −(OPT−1)`

Soundness: suppose some balanced partition cut ≤ OPT−1 transactions. Set
x from that partition and c(e) = [e is cut]. Then constraints 1 and 2 hold
by definition. Constraint 3 holds because an uncut transaction has all its
accounts on one thread. Constraint 4 holds by assumption. So the instance
would be satisfiable. Unsatisfiability therefore proves that no such
partition exists. Nothing else goes into the instance: no reduction, no
symmetry breaking. An auditor needs to read only `instance.py` (≈50 lines)
and `opb.py` (≈40 lines that matter).

### How the proof is made (`scripts/certify/lower.py`, `reduce.py`)

RoundingSat does not finish on the plain instance in 5 minutes on either
slot. Its proof log also grows by more than 1 GB a minute. So it gets an
easier, equivalent-for-our-purposes problem. The steps that link that
problem back to the instance are then written into the proof:

1. **Relaxation** (`reduce.relax`, the same R1–R3 as `bounds.py`):
   - R1: drop pins of zero-weight accounts that sit in only one transaction, repeated until nothing changes.
   - R2: drop transactions left with fewer than two accounts.
   - R3: drop accounts left in no transaction.

   Each step removes constraints or terms, so a solution of the original is
   still a solution of the relaxation. Identical transactions are not merged
   (R4 would need more than weakening to justify). The relaxation is
   renumbered compactly, and each transaction's constraints are anchored on
   its lowest-numbered account instead of the payer. That anchor alone takes
   RoundingSat from more than 200 s to about 1–13 s on these slots.
2. **Symmetry breaking**: the three heaviest accounts get value precedence.
   The i-th heaviest may only use threads 0..i, which gives six unit
   constraints.
3. RoundingSat (proof logging on) solves relaxation + units and answers
   UNSATISFIABLE.
4. `lower.py` rewrites the proof into one about `instance.opb`. Before
   RoundingSat's steps it derives, in the original variables, every solver
   input constraint that is not word for word an instance constraint:
   - `pol`: the balance constraints without the R3 accounts (the instance
     constraint plus weight·(x ≥ 0) for each dropped account), and the cut
     bound without the R2 transactions (plus c(e) ≥ 0).
   - `rup`: pin constraints with the new anchor, `c(e) + ¬x(a,k) + x(b,k) ≥ 1`.
     With c(e) = 0, x(a,k) = 1 and x(b,k) = 0, unit propagation puts the
     payer on k (through a's payer constraints and the one-thread
     constraints), and then b's payer constraint fails.
   - `red` (redundance-based strengthening, [GN21]): each symmetry-breaking
     unit, with a witness that swaps two threads j−1 and j for every account.
     Swapping threads maps the instance onto itself. It moves the account off
     j, and it maps the units derived earlier onto each other. VeriPB checks
     all of this for every unit; it is not assumed.

   Then RoundingSat's own steps follow: variables renamed back to the
   original numbering, input constraint IDs pointed at the instance
   constraints or derived steps above, and its derived IDs shifted past them.

The proof ends with `conclusion UNSAT`, and VeriPB must print
`s VERIFIED UNSATISFIABLE` and exit 0. RoundingSat's proof deletes
constraints, and VeriPB notes that it then switches to "unchecked deletion,
weaker guarantee". That weaker guarantee covers only solutions, not
unsatisfiability. Every `red` step comes before the first deletion, and a
contradiction derived from consequences of the instance proves the instance
unsatisfiable.

## What is trusted, and what is not

Trusted:
- **The definition**: that `instance.py` and `check_partition.py` read the
  block as stated above, and that the encoding argument for `opb.py` holds.
  These are the only places a wrong claim could slip through, and they are
  short on purpose.
- **VeriPB**, the proof checker. `verify.py` runs two separate
  implementations: VeriPB 3.0.2 (Rust) and VeriPB 2.1 (Python/C++). Both must
  accept. Neither is formally verified. VeriPB's formally verified
  counterpart, CakePB (used in the SAT Competition), checks VeriPB-elaborated
  proofs (`veripb -e`). We have not built or run it here yet. That is the natural next step.
- **Python 3**, for running the two checkers.

Not trusted: RoundingSat, Mt-KaHyPar, CP-SAT, `bounds.py`, `cpsat.py`,
`reduce.py`, `produce.py`, and the proof rewriting in `lower.py`. A bug in
any of them can make a certificate fail, never pass. `tamper_test.py`
demonstrates this. It breaks one thing at a time in a certified folder and
expects FAILED each time:

| tamper | rejected by |
| --- | --- |
| first `red` step given another real symmetry (swap of threads 0,1) as witness | VeriPB: checking error at that line |
| one cutting-planes step deleted from the middle | VeriPB: checking error |
| `instance.opb` bound loosened by one | rebuilt instance does not match |
| one account moved to another thread | check_partition: unbalanced, load 121 > cap 120 |
| claim lowered by one | check_partition: cut 25 ≠ claimed 24 |

## Tools and versions

Built by `scripts/certify/build_tools.sh` from pinned commits:

| tool | version | commit |
| --- | --- | --- |
| RoundingSat | master, built with `-Dsoplex=OFF`, logs VeriPB format 2.0 | `d4edbf7908a9bb951fd181940919e0f3ac7ab1ee` (2026-03-03) |
| VeriPB | 3.0.2 (Rust; reads format 2.0 proofs) | `f50be28430c8d141cbdbaa7f6dfae316d150f8e4` (2026-11-18) |
| VeriPB | 2.1.0.post134 (branch `version2`), optional second checker | `b0d55dc87b5aaf55b14747be564a8e9060c081f3` (2025-06-05) |

The certificates below were built with Apple clang 21.0.0, cargo 1.99.1,
cmake 4.4.4, boost 1.92 and gmp 6.3 on an Apple M5 Ultra under macOS 27.
They used Python 3.12.15 from `.venv` (OR-Tools 9.15 and mtkahypar for the
untrusted search). The checkers need only Python 3 and the VeriPB binaries.

We built CaDiCaL and drat-trim for the fallback (a CNF with a DRAT/LRAT
proof) but did not need them. The PB route checks the linear constraints
directly, so there is no CNF encoding of the balance constraints to audit.

## Results (2026-11-26)

| slot | OPT | m / accounts / cap | search | RoundingSat | proof | VeriPB 3 | VeriPB 2 | total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 474291516 | 25 | 435 / 1311 / 120 | 1.7 s | 0.9 s | 19 MB | 0.2 s | 2.8 s | 7 s — **CERTIFIED** |
| 474291439 | 41 | 381 / 1406 / 105 | 9.9 s | 13.0 s | 314 MB | 2.0 s | 35 s | 78 s — **CERTIFIED** |

"Total" covers search, solve, proof rewrite and both checks. RoundingSat
times vary from run to run: 0.3–1.3 s and 1.3–13 s across our runs.

Wrong claims come out FAILED:

| claim | upper | lower | result |
| --- | --- | --- | --- |
| 474291516 = 24 | best partition found cuts 25: rejected | "cut ≤ 23" UNSAT, verified | FAILED |
| 474291439 = 40 | best partition found cuts 41: rejected | "cut ≤ 39" UNSAT, verified | FAILED |
| 474291516 = 26 | partition cuts 25 ≠ 26: rejected | "cut ≤ 25" is satisfiable, no proof | FAILED |
| 474291439 = 42 | partition cuts 41 ≠ 42: rejected | "cut ≤ 41" is satisfiable, no proof | FAILED |

## Limits

- The relaxation can be too weak. If the relaxed instance has a solution
  with cut ≤ OPT−1 while the original does not, there is no proof, and
  `certify.py` says so instead of certifying.
- Proofs are large: hundreds of MB for a 400-transaction slot. Wider windows
  will need CakePB-style elaborated or compressed proofs, or a solver that
  logs VeriPB 3.0 directly.
- RoundingSat's speed depends on presentation, for example the pin anchor.
  A slot that times out (`--seconds`) is reported as FAILED with "no answer
  within N s". It is never reported as certified.

[GN21] S. Gocht, J. Nordström. *Certifying Parity Reasoning Efficiently Using Pseudo-Boolean Proofs.* AAAI 2021 (the redundance rule used for symmetry breaking).
