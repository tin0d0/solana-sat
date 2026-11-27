//! Follows Solana, poses each slot as a SAT problem, races a cold and a warm
//! solver on it, and streams the race to the site.

mod model;
mod rpc;
mod server;
mod solve;

use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use anyhow::Result;
use clap::Parser;
use tokio::sync::{broadcast, mpsc, watch};

use crate::model::{Interner, RawBlock, Window};
use crate::server::{Shared, SlotMessage};
use crate::solve::{Config, Warm, THREADS};

#[derive(Parser)]
#[command(about = "Live incremental SAT on Solana slots")]
struct Args {
    /// Solana JSON-RPC endpoint.
    #[arg(long, env = "SOLANA_RPC", default_value = "https://api.mainnet-beta.solana.com")]
    rpc: String,
    #[arg(long, default_value_t = 8820)]
    port: u16,
    /// Slots in the sliding window.
    #[arg(long, default_value_t = 4)]
    window: usize,
    /// Time each solver gets per slot.
    #[arg(long, default_value_t = 300)]
    budget_ms: u64,
    /// How far a thread's load may exceed an even share.
    #[arg(long, default_value_t = 0.1)]
    epsilon: f64,
    /// Where instances and recorded blocks go.
    #[arg(long, default_value = "data")]
    data: PathBuf,
    /// Save every block fetched, for replay.
    #[arg(long)]
    record: bool,
    /// Replay recorded blocks from this folder instead of following Solana.
    #[arg(long)]
    replay: Option<PathBuf>,
    /// Solve recorded blocks (from --replay) as fast as possible and print
    /// a table instead of serving.
    #[arg(long, requires = "replay")]
    bench: bool,
    /// With --bench, also write one JSON line per slot here.
    #[arg(long, requires = "bench")]
    bench_out: Option<PathBuf>,
    /// Keep this many instance files on disk.
    #[arg(long, default_value_t = 2000)]
    keep_instances: usize,
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "info".into()),
        )
        .init();
    let args = Args::parse();
    let config = Config {
        threads: THREADS,
        window: args.window,
        budget_ms: args.budget_ms,
        epsilon: args.epsilon,
    };
    if args.bench {
        return bench(args.replay.as_deref().expect("required"), &config, args.bench_out.as_deref());
    }
    let instances = args.data.join("instances");
    std::fs::create_dir_all(&instances)?;
    let recordings = args.data.join("blocks");
    if args.record {
        std::fs::create_dir_all(&recordings)?;
    }

    let (blocks_tx, blocks_rx) = mpsc::channel::<RawBlock>(64);
    let (tips_tx, tips_rx) = watch::channel((0u64, 0u64));
    let (live, _) = broadcast::channel::<String>(256);
    let shared = Arc::new(Mutex::new(Shared::new(config)));

    match &args.replay {
        Some(folder) => {
            tokio::spawn(replay(folder.clone(), blocks_tx, tips_tx));
        }
        None => {
            tokio::spawn(rpc::follow(rpc::Rpc::new(args.rpc.clone()), blocks_tx, tips_tx));
        }
    }

    {
        let (shared, live) = (shared.clone(), live.clone());
        let record = args.record.then_some(recordings);
        let keep = args.keep_instances;
        std::thread::spawn(move || {
            if let Err(error) = solve_loop(config, blocks_rx, shared, live, instances, record, keep) {
                tracing::error!("solve loop stopped: {error:#}");
                std::process::exit(1);
            }
        });
    }

    tokio::spawn(server::status_loop(shared.clone(), live.clone(), tips_rx));
    server::serve(args.port, shared, live, args.data.join("instances")).await
}

fn solve_loop(
    config: Config,
    mut blocks: mpsc::Receiver<RawBlock>,
    shared: Arc<Mutex<Shared>>,
    live: broadcast::Sender<String>,
    instances: PathBuf,
    record: Option<PathBuf>,
    keep: usize,
) -> Result<()> {
    let mut interner = Interner::default();
    let mut window = Window::new(config.window);
    let mut warm = Warm::new();
    let mut written: std::collections::VecDeque<PathBuf> = Default::default();

    while let Some(mut raw) = blocks.blocking_recv() {
        // Under load, solve only the newest block and count the rest skipped;
        // they still enter the window so it stays a true window of slots.
        let mut pending = Vec::new();
        while let Ok(next) = blocks.try_recv() {
            pending.push(std::mem::replace(&mut raw, next));
        }
        for block in pending.iter().chain(std::iter::once(&raw)) {
            if let Some(folder) = &record {
                std::fs::write(folder.join(format!("{}.json", block.slot)), serde_json::to_vec(block)?)?;
            }
        }
        let behind = pending.len();
        for block in pending {
            let block = interner.block(&block);
            window.push(block.clone());
            warm.sync(&window, &block)?;
        }
        let block = interner.block(&raw);
        window.push(block.clone());
        warm.sync(&window, &block)?;

        let (cold, warm_run) = std::thread::scope(|scope| {
            let cold = scope.spawn(|| solve::cold(&window, &config));
            let warm_run = warm.solve(&config);
            (cold.join().expect("cold solver panicked"), warm_run)
        });
        let (cold, wcnf, vars, clauses) = cold?;
        let warm_run = warm_run?;

        let path = instances.join(format!("{}.wcnf", block.slot));
        std::fs::write(&path, wcnf)?;
        written.push_back(path);
        while written.len() > keep {
            let _ = std::fs::remove_file(written.pop_front().expect("non-empty"));
        }

        let message = SlotMessage::new(block.slot, window.stats(), vars, clauses, cold, warm_run);
        tracing::info!(
            "slot {} txs {} window {} cold {:?}@{:?}ms warm {:?}@{:?}ms",
            message.slot, message.stats.txs, message.stats.window_txs,
            message.cold.best, message.cold.best_ms.map(|m| m as u64),
            message.warm.best, message.warm.best_ms.map(|m| m as u64),
        );
        let json = {
            let mut shared = shared.lock().expect("lock");
            shared.skipped_solving += behind as u64;
            shared.warm_restarts = warm.restarts;
            shared.record(message)
        };
        let _ = live.send(json);
    }
    Ok(())
}

/// Feeds recorded blocks in slot order at Solana's pace.
async fn replay(folder: PathBuf, blocks: mpsc::Sender<RawBlock>, tips: watch::Sender<(u64, u64)>) {
    let mut files: Vec<PathBuf> = std::fs::read_dir(&folder)
        .map(|entries| entries.filter_map(|e| e.ok().map(|e| e.path())).collect())
        .unwrap_or_default();
    files.retain(|p| p.extension().is_some_and(|e| e == "json"));
    files.sort_by_key(|p| p.file_stem().and_then(|s| s.to_str()?.parse::<u64>().ok()));
    tracing::info!("replaying {} blocks from {}", files.len(), folder.display());
    for file in files {
        let Ok(bytes) = std::fs::read(&file) else { continue };
        let Ok(block) = serde_json::from_slice::<RawBlock>(&bytes) else { continue };
        let _ = tips.send((block.slot, 0));
        if blocks.send(block).await.is_err() {
            return;
        }
        tokio::time::sleep(Duration::from_millis(400)).await;
    }
    tracing::info!("replay finished");
}

/// Replays recordings through both solvers back to back and prints a table.
fn bench(folder: &std::path::Path, config: &Config, out: Option<&std::path::Path>) -> Result<()> {
    use std::io::Write as _;
    let mut out = out.map(std::fs::File::create).transpose()?;
    let mut files: Vec<PathBuf> = std::fs::read_dir(folder)?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|e| e == "json"))
        .collect();
    files.sort_by_key(|p| p.file_stem().and_then(|s| s.to_str()?.parse::<u64>().ok()));
    let mut interner = Interner::default();
    let mut window = Window::new(config.window);
    let mut warm = Warm::new();
    println!("{:>10} {:>6} {:>7} {:>8}  {:>22}  {:>22}", "slot", "wtxs", "vars", "clauses", "cold best@ms (first)", "warm best@ms (first)");
    for file in files {
        let raw: RawBlock = serde_json::from_slice(&std::fs::read(&file)?)?;
        let block = interner.block(&raw);
        window.push(block.clone());
        warm.sync(&window, &block)?;
        let (cold, _, vars, clauses) = solve::cold(&window, config)?;
        let warm_run = warm.solve(config)?;
        let show = |r: &solve::Run| format!("{}{}@{:.0} ({:.0})",
            r.best.map_or("-".into(), |b| b.to_string()), if r.proved { "*" } else { "" },
            r.best_ms.unwrap_or(r.total_ms), r.first_ms.unwrap_or(f64::NAN));
        println!("{:>10} {:>6} {:>7} {:>8}  {:>22}  {:>22}", raw.slot, window.stats().window_txs, vars, clauses, show(&cold), show(&warm_run));
        if let Some(out) = out.as_mut() {
            let line = serde_json::json!({
                "slot": raw.slot,
                "window_slots": window.blocks.iter().map(|b| b.slot).collect::<Vec<_>>(),
                "window_txs": window.stats().window_txs,
                "vars": vars, "clauses": clauses, "cold": cold, "warm": warm_run,
            });
            writeln!(out, "{line}")?;
        }
    }
    Ok(())
}
