//! Replays recorded Solana blocks through Agave's own unified-scheduler logic
//! (`solana-unified-scheduler-logic`, pinned to the release mainnet runs) and
//! reports how long each block takes on N handler threads, with each
//! transaction's compute units consumed standing in for its execution time.
//!
//! What is Agave's: the lock state machine that decides which transactions
//! are runnable (`schedule_task`, `deschedule_task`,
//! `schedule_next_unblocked_task`). What is modelled here, following
//! `solana-unified-scheduler-pool` 4.4.0 for block verification: no limit on
//! running tasks, every runnable task goes onto one FIFO channel, and N
//! handler threads take from it as they come free. The whole block is
//! available at time 0, the best case for the scheduler.
//!
//! Each transaction is rebuilt as a synthetic transaction with exactly the
//! landed transaction's writable and read-only accounts (fee payer first),
//! which is all the lock logic reads.
//!
//!     cargo run --release -- ../data/month-locks --threads 4,8,12,16 > out.jsonl

use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, VecDeque};
use std::path::{Path, PathBuf};
use std::str::FromStr;

use anyhow::{Context, Result};
use clap::Parser;
use serde::Deserialize;
use agave_transaction_view::transaction_view::SanitizedTransactionView;
use bytes::Bytes;
use solana_hash::Hash;
use solana_instruction::{AccountMeta, Instruction};
use solana_message::{v0, AddressLookupTableAccount, VersionedMessage};
use solana_pubkey::Pubkey;
use solana_runtime_transaction::runtime_transaction::{ReplayTransaction, RuntimeTransaction};
use solana_runtime_transaction::sanitize_config::sanitize_config;
use solana_signature::Signature;
use solana_transaction::sanitized::MessageHash;
use solana_transaction::versioned::VersionedTransaction;
use std::collections::HashSet;
use solana_unified_scheduler_logic::{Capability, SchedulingStateMachine, Task, UsageQueue};

#[derive(Parser)]
struct Args {
    /// Folder of blocks from scripts/record_full.py, or one block file.
    input: PathBuf,
    /// Handler thread counts to simulate.
    #[arg(long, value_delimiter = ',', default_value = "4,8,12,16")]
    threads: Vec<usize>,
    /// Also print every transaction's start time, for independent checking.
    #[arg(long)]
    starts: bool,
}

#[derive(Deserialize)]
struct Block {
    slot: u64,
    txs: Vec<Tx>,
}

#[derive(Deserialize)]
struct Tx {
    w: Vec<String>,
    r: Vec<String>,
    cu: u64,
}

/// The landed transaction's locks as a transaction Agave can schedule: a v0
/// transaction whose only static keys are the fee payer and a program id,
/// with every other account loaded through one address lookup table, built
/// the way Agave's own scheduler tests build one (sanitize, then resolve the
/// loaded addresses explicitly). Real transactions carry dozens of accounts
/// the same way; a legacy message that large would not parse.
fn synthetic(tx: &Tx) -> Result<ReplayTransaction> {
    let key = |s: &String| Pubkey::from_str(s).with_context(|| format!("bad pubkey {s}"));
    let payer = key(&tx.w[0])?;
    let program = Pubkey::default();
    let mut metas = Vec::new();
    let mut table = Vec::new();
    for a in &tx.w[1..] {
        let k = key(a)?;
        if k != payer && !table.contains(&k) {
            metas.push(AccountMeta::new(k, false));
            table.push(k);
        }
    }
    for a in &tx.r {
        let k = key(a)?;
        if k != payer && k != program && !tx.w.contains(a) && !table.contains(&k) {
            metas.push(AccountMeta::new_readonly(k, false));
            table.push(k);
        }
    }
    // The default program id is one read-only static key on every
    // transaction; read locks never conflict, so it changes nothing.
    let instruction = Instruction { program_id: program, accounts: metas, data: vec![] };
    let lookup = AddressLookupTableAccount { key: Pubkey::new_from_array([7; 32]), addresses: table.clone() };
    let message = v0::Message::try_compile(&payer, &[instruction], &[lookup], Hash::default())?;
    let loaded = match message.address_table_lookups.first() {
        Some(l) => v0::LoadedAddresses {
            writable: l.writable_indexes.iter().map(|&i| table[i as usize]).collect(),
            readonly: l.readonly_indexes.iter().map(|&i| table[i as usize]).collect(),
        },
        None => v0::LoadedAddresses::default(),
    };
    let versioned = VersionedTransaction {
        signatures: vec![Signature::default()],
        message: VersionedMessage::V0(message),
    };
    let data = Bytes::from(wincode::serialize(&versioned)?);
    let view = SanitizedTransactionView::try_new_sanitized(data, &sanitize_config())
        .map_err(|e| anyhow::anyhow!("sanitize: {e:?}"))?;
    let static_tx = RuntimeTransaction::<SanitizedTransactionView<_>>::try_new(view, MessageHash::Compute, None)
        .map_err(|e| anyhow::anyhow!("runtime tx: {e:?}"))?;
    ReplayTransaction::try_new(static_tx, Some(loaded), &HashSet::new())
        .map_err(|e| anyhow::anyhow!("resolve: {e:?}"))
}

/// Durations: compute units, at least 1 so every transaction takes time.
fn duration(tx: &Tx) -> u64 {
    tx.cu.max(1)
}

struct Outcome {
    makespan: u64,
    starts: Vec<u64>,
}

/// Agave's state machine may be initialised only once per thread, so every
/// simulation runs on a fresh thread of its own.
fn simulate(block: &Block, threads: usize) -> Result<Outcome> {
    std::thread::scope(|scope| {
        scope
            .spawn(|| simulate_on_this_thread(block, threads))
            .join()
            .expect("simulation thread panicked")
    })
}

fn simulate_on_this_thread(block: &Block, threads: usize) -> Result<Outcome> {
    // SAFETY: `simulate` gives every call a new thread, and this machine and
    // its usage queues never leave it.
    let mut machine = unsafe {
        SchedulingStateMachine::exclusively_initialize_current_thread_for_scheduling(None, None)
    };
    let mut queues: HashMap<Pubkey, UsageQueue> = HashMap::new();
    let tasks: Vec<Task> = block
        .txs
        .iter()
        .enumerate()
        .map(|(i, tx)| {
            let transaction = synthetic(tx)?;
            Ok(SchedulingStateMachine::create_task(transaction, i as u128, &mut |key| {
                // FIFO queueing, as the pool uses for block verification.
                queues.entry(key).or_insert_with(|| UsageQueue::new(&Capability::FifoQueueing)).clone()
            }))
        })
        .collect::<Result<_>>()?;

    let mut runnable: VecDeque<Task> = VecDeque::new();
    for task in &tasks {
        if let Some(task) = machine.schedule_or_buffer_task(task.clone(), false) {
            runnable.push_back(task);
        }
    }
    while let Some(task) = machine.schedule_next_unblocked_task() {
        runnable.push_back(task);
    }

    let mut starts = vec![u64::MAX; tasks.len()];
    // (finish time, task index): ties finish in block order.
    let mut running: BinaryHeap<Reverse<(u64, usize)>> = BinaryHeap::new();
    let mut idle = threads;
    let mut now = 0u64;
    let mut done = 0usize;
    while done < tasks.len() {
        while idle > 0 {
            let Some(task) = runnable.pop_front() else { break };
            let i = task.task_id() as usize;
            starts[i] = now;
            running.push(Reverse((now + duration(&block.txs[i]), i)));
            idle -= 1;
        }
        let Reverse((finish, i)) = running.pop().context("deadlock: nothing running")?;
        now = finish;
        machine.deschedule_task(&tasks[i]);
        idle += 1;
        done += 1;
        while let Some(task) = machine.schedule_next_unblocked_task() {
            runnable.push_back(task);
        }
    }
    Ok(Outcome { makespan: now, starts })
}

/// Longest chain of conflicting transactions in block order: no schedule of
/// this block, on any number of threads, can finish sooner.
fn critical_path(block: &Block) -> u64 {
    let mut last_write: HashMap<&str, usize> = HashMap::new();
    let mut readers: HashMap<&str, Vec<usize>> = HashMap::new();
    let mut finish = vec![0u64; block.txs.len()];
    for (i, tx) in block.txs.iter().enumerate() {
        let mut ready = 0;
        for a in &tx.w {
            if let Some(&p) = last_write.get(a.as_str()) {
                ready = ready.max(finish[p]);
            }
            for &p in readers.get(a.as_str()).map(Vec::as_slice).unwrap_or_default() {
                ready = ready.max(finish[p]);
            }
        }
        for a in &tx.r {
            if tx.w.contains(a) {
                continue;
            }
            if let Some(&p) = last_write.get(a.as_str()) {
                ready = ready.max(finish[p]);
            }
        }
        finish[i] = ready + duration(tx);
        for a in &tx.w {
            last_write.insert(a, i);
            readers.remove(a.as_str());
        }
        for a in &tx.r {
            if !tx.w.contains(a) {
                readers.entry(a).or_default().push(i);
            }
        }
    }
    finish.into_iter().max().unwrap_or(0)
}

fn blocks(input: &Path) -> Result<Vec<PathBuf>> {
    if input.is_file() {
        return Ok(vec![input.to_owned()]);
    }
    let mut files: Vec<PathBuf> = std::fs::read_dir(input)?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|e| e == "json"))
        .collect();
    files.sort();
    Ok(files)
}

fn main() -> Result<()> {
    let args = Args::parse();
    for file in blocks(&args.input)? {
        let block: Block = serde_json::from_slice(&std::fs::read(&file)?)?;
        let total: u64 = block.txs.iter().map(duration).sum();
        let mut runs = serde_json::Map::new();
        let mut all_starts = serde_json::Map::new();
        for &n in &args.threads {
            let outcome = simulate(&block, n)?;
            runs.insert(n.to_string(), outcome.makespan.into());
            if args.starts {
                all_starts.insert(n.to_string(), outcome.starts.into());
            }
        }
        let mut line = serde_json::json!({
            "slot": block.slot,
            "txs": block.txs.len(),
            "total_cu": total,
            "critical_path": critical_path(&block),
            "agave": runs,
        });
        if args.starts {
            line["starts"] = all_starts.into();
        }
        println!("{line}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tx(w: &[&str], r: &[&str], cu: u64) -> Tx {
        let k = |n: &str| Pubkey::new_from_array([n.as_bytes()[0]; 32]).to_string();
        Tx { w: w.iter().map(|s| k(s)).collect(), r: r.iter().map(|s| k(s)).collect(), cu }
    }

    #[test]
    fn conflicting_writes_serialise_and_independent_ones_overlap() {
        // a and b both write X; c is independent.
        let block = Block { slot: 1, txs: vec![tx(&["a", "X"], &[], 10), tx(&["b", "X"], &[], 10), tx(&["c"], &[], 10)] };
        assert_eq!(simulate(&block, 4).unwrap().makespan, 20);
        assert_eq!(simulate(&block, 1).unwrap().makespan, 30);
        assert_eq!(critical_path(&block), 20);
    }

    #[test]
    fn readers_share_and_a_writer_waits_for_them() {
        // Two readers of X run together; the writer of X waits for both.
        let block = Block { slot: 1, txs: vec![tx(&["a"], &["X"], 10), tx(&["b"], &["X"], 7), tx(&["c", "X"], &[], 5)] };
        let out = simulate(&block, 4).unwrap();
        assert_eq!(out.starts, vec![0, 0, 10]);
        assert_eq!(out.makespan, 15);
        assert_eq!(critical_path(&block), 15);
    }
}
