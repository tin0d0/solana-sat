//! The problem each slot poses, and the two solvers that race on it.
//!
//! Every writable account in the window goes to one of `THREADS` threads.
//! Each transaction counts toward its fee payer's thread, and every thread's
//! load must stay within `epsilon` of an even share. A transaction is *split*
//! when its writable accounts land on more than one thread; the goal is to
//! split as few as possible. That is balanced hypergraph partitioning
//! (accounts are vertices, transactions are hyperedges), which is NP-hard.
//!
//! Encoding:
//! - `a[x][k]`: account `x` is on thread `k`, exactly one per account.
//! - `r[t]`: transaction `t` may be split. For consecutive accounts `x, y` of
//!   `t` (taken in a cycle) and every `k`: `r[t] ∨ ¬a[x][k] ∨ a[y][k]`, so an
//!   unsplit transaction keeps all its accounts on one thread.
//! - one pseudo-boolean bound per thread over the payer literals, weighted
//!   by how many window transactions each payer sent, bounded by the cap; one
//!   over the `r[t]`, bounded by the current best minus one. Both use the
//!   dynamic polynomial watchdog encoding, which stays small for the large
//!   bounds here (a totalizer needs O(n·k) clauses).
//!
//! Both solvers get the same constraints for the window and the same budget.
//! The cold one builds them from scratch every slot. The warm one is a single
//! incremental CaDiCaL that lives across slots: each new block adds its
//! transactions' clauses, and transactions leaving the window are switched
//! off for good with the unit `r[t]`. What it keeps is what it learned about
//! accounts that recur, and the phases of its last solution.

use std::collections::{HashMap, VecDeque};
use std::fmt::Write as _;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, OnceLock};
use std::time::Instant;

use anyhow::Result;
use rustsat::encodings::pb::{BoundUpper, BoundUpperIncremental, DynamicPolyWatchdog};
use rustsat::encodings::CollectClauses;
use rustsat::instances::{BasicVarManager, Cnf, ManageVars};
use rustsat::solvers::{ControlSignal, Solve, SolveIncremental, SolverResult, Terminate};
use rustsat::types::{Assignment, Clause, Lit, TernaryVal};
use rustsat_cadical::CaDiCaL;
use serde::Serialize;

use crate::model::{AccountId, Block, Window};

pub const THREADS: usize = 4;
type Threads = [Lit; THREADS];

#[derive(Clone, Copy, Debug, Serialize)]
pub struct Config {
    pub threads: usize,
    pub window: usize,
    pub budget_ms: u64,
    pub epsilon: f64,
}

/// The result of one solver on one slot. See docs/contract.md.
#[derive(Clone, Debug, Default, Serialize)]
pub struct Run {
    pub best: Option<usize>,
    pub first_ms: Option<f64>,
    pub best_ms: Option<f64>,
    pub total_ms: f64,
    pub proved: bool,
    pub steps: u32,
}

/// The most transactions any one thread may carry.
pub fn cap(window_txs: usize, epsilon: f64) -> usize {
    // Integer maths in thousandths: with floats, 400 / 4 * 1.1 rounds up to 111.
    let scale = 1000 + (epsilon * 1000.0).round() as usize;
    (window_txs * scale).div_ceil(1000 * THREADS)
}

// ---------------------------------------------------------------------------
// Clauses

fn new_threads(vm: &mut dyn ManageVars) -> Threads {
    std::array::from_fn(|_| vm.new_lit())
}

fn account_clauses<C: CollectClauses>(threads: &Threads, col: &mut C) -> Result<()> {
    col.add_clause(threads.iter().copied().collect())?;
    for i in 0..THREADS {
        for j in i + 1..THREADS {
            col.add_clause(Clause::from([!threads[i], !threads[j]]))?;
        }
    }
    Ok(())
}

fn tx_clauses<C: CollectClauses>(relax: Lit, writes: &[&Threads], col: &mut C) -> Result<()> {
    let n = writes.len();
    if n < 2 {
        return Ok(());
    }
    // With two accounts the cycle is x→y, y→x; with more it closes the loop.
    for i in 0..n {
        let (x, y) = (writes[i], writes[(i + 1) % n]);
        for k in 0..THREADS {
            col.add_clause(Clause::from([relax, !x[k], y[k]]))?;
        }
    }
    Ok(())
}

/// A transaction as the encoding sees it.
struct TxLits {
    relax: Lit,
    writes: Vec<AccountId>,
}

/// Accounts and their thread literals, created the first time they're used.
#[derive(Default)]
struct Accounts {
    lits: HashMap<AccountId, Threads>,
}

impl Accounts {
    fn get<C: CollectClauses>(
        &mut self,
        account: AccountId,
        vm: &mut dyn ManageVars,
        col: &mut C,
    ) -> Result<Threads> {
        if let Some(threads) = self.lits.get(&account) {
            return Ok(*threads);
        }
        let threads = new_threads(vm);
        account_clauses(&threads, col)?;
        self.lits.insert(account, threads);
        Ok(threads)
    }

    fn add_tx<C: CollectClauses>(
        &mut self,
        writes: &[AccountId],
        vm: &mut dyn ManageVars,
        col: &mut C,
    ) -> Result<TxLits> {
        let relax = vm.new_lit();
        let threads = writes
            .iter()
            .map(|&account| self.get(account, vm, col))
            .collect::<Result<Vec<_>>>()?;
        tx_clauses(relax, &threads.iter().collect::<Vec<_>>(), col)?;
        Ok(TxLits {
            relax,
            writes: writes.to_vec(),
        })
    }
}

/// Encodes every thread's load cap and returns the assumptions that enforce it.
fn load_caps<C: CollectClauses>(
    txs: &[&TxLits],
    accounts: &Accounts,
    cap: usize,
    vm: &mut dyn ManageVars,
    col: &mut C,
) -> Result<Vec<Lit>> {
    let mut weights: HashMap<AccountId, usize> = HashMap::new();
    for tx in txs {
        *weights.entry(tx.writes[0]).or_default() += 1;
    }
    let mut assumptions = Vec::new();
    for k in 0..THREADS {
        let mut load: DynamicPolyWatchdog = weights
            .iter()
            .map(|(payer, &weight)| (accounts.lits[payer][k], weight))
            .collect();
        load.encode_ub(cap..=cap, col, vm)?;
        assumptions.extend(load.enforce_ub(cap).map_err(|e| anyhow::anyhow!("{e}"))?);
    }
    Ok(assumptions)
}

// ---------------------------------------------------------------------------
// Deadline

fn epoch() -> Instant {
    static START: OnceLock<Instant> = OnceLock::new();
    *START.get_or_init(Instant::now)
}

/// A deadline a solver's terminator can read while it runs.
#[derive(Clone, Default)]
struct Deadline(Arc<AtomicU64>);

impl Deadline {
    fn set(&self, at: Instant) {
        self.0
            .store(at.duration_since(epoch()).as_nanos() as u64, Ordering::Relaxed);
    }

    fn passed(&self) -> bool {
        epoch().elapsed().as_nanos() as u64 >= self.0.load(Ordering::Relaxed)
    }

    fn attach(&self, solver: &mut CaDiCaL<'static, 'static>) {
        let deadline = self.clone();
        solver.attach_terminator(move || {
            if deadline.passed() {
                ControlSignal::Terminate
            } else {
                ControlSignal::Continue
            }
        });
    }
}

// ---------------------------------------------------------------------------
// Search

fn splits(solution: &Assignment, txs: &[&TxLits], accounts: &Accounts) -> usize {
    let thread = |account: &AccountId| {
        accounts.lits[account]
            .iter()
            .position(|&lit| solution.lit_value(lit) == TernaryVal::True)
    };
    txs.iter()
        .filter(|tx| {
            let first = thread(&tx.writes[0]);
            tx.writes[1..].iter().any(|account| thread(account) != first)
        })
        .count()
}

/// Finds the fewest splits it can within the budget: one balanced solution,
/// then tighter bounds on the split count until UNSAT or time runs out.
fn search(
    solver: &mut CaDiCaL<'static, 'static>,
    vm: &mut dyn ManageVars,
    txs: &[&TxLits],
    accounts: &Accounts,
    caps: &[Lit],
    deadline: &Deadline,
    started: Instant,
) -> Result<Run> {
    let mut run = Run::default();
    let ms = || started.elapsed().as_secs_f64() * 1000.0;
    let mut split_total: DynamicPolyWatchdog = txs.iter().map(|tx| (tx.relax, 1)).collect();
    let mut assumptions = caps.to_vec();
    loop {
        if deadline.passed() {
            break;
        }
        run.steps += 1;
        match solver.solve_assumps(&assumptions)? {
            SolverResult::Sat => {
                let found = splits(&solver.full_solution()?, txs, accounts);
                let now = ms();
                run.first_ms.get_or_insert(now);
                run.best = Some(found);
                run.best_ms = Some(now);
                if found == 0 {
                    run.proved = true;
                    break;
                }
                let bound = found - 1;
                split_total.encode_ub_change(bound..=bound, solver, vm)?;
                assumptions = caps.to_vec();
                assumptions.extend(split_total.enforce_ub(bound).map_err(|e| anyhow::anyhow!("{e}"))?);
            }
            SolverResult::Unsat => {
                // With no bound yet this means the caps themselves can't hold.
                run.proved = run.best.is_some();
                break;
            }
            SolverResult::Interrupted => break,
        }
    }
    run.total_ms = ms();
    Ok(run)
}

// ---------------------------------------------------------------------------
// Cold

/// Solves the window from scratch, and returns the instance as a MaxSAT
/// problem (WCNF) for the open dataset.
pub fn cold(window: &Window, config: &Config) -> Result<(Run, String, usize, usize)> {
    let started = Instant::now();
    let deadline = Deadline::default();
    deadline.set(started + std::time::Duration::from_millis(config.budget_ms));

    let mut vm = BasicVarManager::default();
    let mut cnf = Cnf::new();
    let mut accounts = Accounts::default();
    let txs = window
        .txs()
        .map(|tx| accounts.add_tx(&tx.writes, &mut vm, &mut cnf))
        .collect::<Result<Vec<_>>>()?;
    let refs: Vec<&TxLits> = txs.iter().collect();
    let cap = cap(refs.len(), config.epsilon);
    let caps = load_caps(&refs, &accounts, cap, &mut vm, &mut cnf)?;

    let wcnf = wcnf(&cnf, &caps, &refs, window, cap);
    let (vars, clauses) = (vm.n_used() as usize, cnf.len());

    let mut solver = CaDiCaL::default();
    deadline.attach(&mut solver);
    solver.extend(cnf.into_iter());
    let run = search(&mut solver, &mut vm, &refs, &accounts, &caps, &deadline, started)?;
    Ok((run, wcnf, vars, clauses))
}

/// Hard clauses are the encoding plus the load caps as units; each soft
/// clause `¬r[t]` costs 1, so the optimum is the fewest split transactions.
fn wcnf(cnf: &Cnf, caps: &[Lit], txs: &[&TxLits], window: &Window, cap: usize) -> String {
    let dimacs = |lit: &Lit| lit.to_ipasir();
    let mut out = String::new();
    let first = window.blocks.front().map_or(0, |b| b.slot);
    let last = window.blocks.back().map_or(0, |b| b.slot);
    let _ = writeln!(out, "c Balanced {THREADS}-thread partition of Solana slots {first}..={last}");
    let _ = writeln!(out, "c {} transactions, thread cap {cap}; soft clauses count split transactions", txs.len());
    for clause in cnf.iter() {
        out.push('h');
        for lit in clause.iter() {
            let _ = write!(out, " {}", dimacs(lit));
        }
        out.push_str(" 0\n");
    }
    for lit in caps {
        let _ = writeln!(out, "h {} 0", dimacs(lit));
    }
    for tx in txs {
        let _ = writeln!(out, "1 {} 0", dimacs(&!tx.relax));
    }
    out
}

// ---------------------------------------------------------------------------
// Warm

pub struct Warm {
    solver: CaDiCaL<'static, 'static>,
    vm: BasicVarManager,
    accounts: Accounts,
    blocks: VecDeque<(u64, Vec<TxLits>)>,
    deadline: Deadline,
    age: usize,
    pub restarts: usize,
}

/// Old encodings pile up inside the warm solver; it starts over this often.
const WARM_LIFETIME_SLOTS: usize = 600;

impl Warm {
    pub fn new() -> Self {
        let mut solver = CaDiCaL::default();
        let deadline = Deadline::default();
        deadline.attach(&mut solver);
        Self {
            solver,
            vm: BasicVarManager::default(),
            accounts: Accounts::default(),
            blocks: VecDeque::new(),
            deadline,
            age: 0,
            restarts: 0,
        }
    }

    /// Brings the solver up to date with the window: retires blocks that left,
    /// adds the one that arrived. Starts over when it has run long enough.
    pub fn sync(&mut self, window: &Window, added: &Block) -> Result<()> {
        self.age += 1;
        if self.age > WARM_LIFETIME_SLOTS {
            let restarts = self.restarts + 1;
            *self = Self::new();
            self.restarts = restarts;
            for block in &window.blocks {
                self.add(block)?;
            }
            return Ok(());
        }
        let first = window.blocks.front().map_or(u64::MAX, |b| b.slot);
        while self.blocks.front().is_some_and(|(slot, _)| *slot < first) {
            let (_, txs) = self.blocks.pop_front().expect("checked");
            for tx in txs {
                self.solver.add_unit(tx.relax)?;
            }
        }
        if self.blocks.is_empty() {
            // First slot, or catching up after a gap.
            for block in &window.blocks {
                self.add(block)?;
            }
        } else {
            self.add(added)?;
        }
        Ok(())
    }

    fn add(&mut self, block: &Block) -> Result<()> {
        let txs = block
            .txs
            .iter()
            .map(|tx| self.accounts.add_tx(&tx.writes, &mut self.vm, &mut self.solver))
            .collect::<Result<Vec<_>>>()?;
        self.blocks.push_back((block.slot, txs));
        Ok(())
    }

    pub fn solve(&mut self, config: &Config) -> Result<Run> {
        let started = Instant::now();
        self.deadline
            .set(started + std::time::Duration::from_millis(config.budget_ms));
        let refs: Vec<&TxLits> = self.blocks.iter().flat_map(|(_, txs)| txs).collect();
        let cap = cap(refs.len(), config.epsilon);
        let caps = load_caps(&refs, &self.accounts, cap, &mut self.vm, &mut self.solver)?;
        search(
            &mut self.solver,
            &mut self.vm,
            &refs,
            &self.accounts,
            &caps,
            &self.deadline,
            started,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::{Interner, RawBlock};

    fn block(interner: &mut Interner, slot: u64, txs: &[&[&str]]) -> Block {
        interner.block(&RawBlock {
            slot,
            txs: txs
                .iter()
                .map(|tx| tx.iter().map(|s| s.to_string()).collect())
                .collect(),
        })
    }

    const CONFIG: Config = Config {
        threads: THREADS,
        window: 2,
        budget_ms: 2_000,
        epsilon: 0.0,
    };

    /// Eight transactions, one shared account: with an even cap of two per
    /// thread, at least six must split. Small enough to prove.
    fn star(interner: &mut Interner, slot: u64) -> Block {
        let payers: Vec<String> = (0..8).map(|i| format!("p{slot}-{i}")).collect();
        let txs: Vec<Vec<&str>> = payers.iter().map(|p| vec![p.as_str(), "hub"]).collect();
        let refs: Vec<&[&str]> = txs.iter().map(|t| t.as_slice()).collect();
        block(interner, slot, &refs)
    }

    #[test]
    fn cold_finds_and_proves_the_optimum() {
        let mut interner = Interner::default();
        let mut window = Window::new(2);
        window.push(star(&mut interner, 1));
        let (run, wcnf, _, _) = cold(&window, &CONFIG).unwrap();
        assert_eq!(run.best, Some(6));
        assert!(run.proved);
        assert_eq!(wcnf.lines().filter(|l| l.starts_with("1 ")).count(), 8);
    }

    #[test]
    fn warm_agrees_with_cold_as_the_window_slides() {
        let mut interner = Interner::default();
        let mut window = Window::new(2);
        let mut warm = Warm::new();
        for slot in 1..=4 {
            let added = star(&mut interner, slot);
            window.push(added.clone());
            warm.sync(&window, &added).unwrap();
            let (cold_run, ..) = cold(&window, &CONFIG).unwrap();
            let warm_run = warm.solve(&CONFIG).unwrap();
            assert!(cold_run.proved && warm_run.proved, "slot {slot}");
            assert_eq!(cold_run.best, warm_run.best, "slot {slot}");
        }
        // Two blocks of 8 around one hub, 4 per thread: 12 must split.
        assert_eq!(warm.solve(&CONFIG).unwrap().best, Some(12));
    }

    #[test]
    fn cap_is_exact_at_multiples_of_forty() {
        assert_eq!(cap(400, 0.1), 110);
        assert_eq!(cap(401, 0.1), 111);
        assert_eq!(cap(8, 0.0), 2);
    }

    #[test]
    fn unrelated_transactions_never_split() {
        let mut interner = Interner::default();
        let mut window = Window::new(1);
        window.push(block(&mut interner, 1, &[&["a", "b"], &["c", "d"], &["e"], &["f", "g"]]));
        let (run, ..) = cold(&window, &CONFIG).unwrap();
        assert_eq!(run.best, Some(0));
        assert!(run.proved);
    }
}
