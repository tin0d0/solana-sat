//! The live feed and the small HTTP API. See docs/contract.md.

use std::collections::VecDeque;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use anyhow::Result;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::State;
use axum::response::IntoResponse;
use axum::routing::get;
use axum::{Json, Router};
use serde::Serialize;
use serde_json::{json, Value};
use tokio::sync::{broadcast, watch};
use tower_http::services::ServeDir;

use crate::model::WindowStats;
use crate::solve::{Config, Run};

const HISTORY: usize = 300;

#[derive(Clone, Debug, Serialize)]
pub struct SlotMessage {
    #[serde(rename = "type")]
    kind: &'static str,
    pub slot: u64,
    at: u64,
    #[serde(flatten)]
    pub stats: WindowStats,
    vars: usize,
    clauses: usize,
    pub cold: Run,
    pub warm: Run,
}

impl SlotMessage {
    pub fn new(slot: u64, stats: WindowStats, vars: usize, clauses: usize, cold: Run, warm: Run) -> Self {
        let at = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_millis() as u64);
        Self { kind: "slot", slot, at, stats, vars, clauses, cold, warm }
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Winner {
    Warm,
    Cold,
    Tie,
}

/// Fewer splits wins; equal splits, the faster one wins.
pub fn winner(cold: &Run, warm: &Run) -> Winner {
    match (cold.best, warm.best) {
        (None, None) => Winner::Tie,
        (None, Some(_)) => Winner::Warm,
        (Some(_), None) => Winner::Cold,
        (Some(c), Some(w)) if w < c => Winner::Warm,
        (Some(c), Some(w)) if c < w => Winner::Cold,
        _ => match (cold.best_ms, warm.best_ms) {
            (Some(c), Some(w)) if w < c => Winner::Warm,
            (Some(c), Some(w)) if c < w => Winner::Cold,
            _ => Winner::Tie,
        },
    }
}

pub struct Shared {
    config: Config,
    history: VecDeque<SlotMessage>,
    solved: u64,
    warm_wins: u64,
    cold_wins: u64,
    ties: u64,
    pub skipped_solving: u64,
    pub warm_restarts: usize,
}

impl Shared {
    pub fn new(config: Config) -> Self {
        Self {
            config,
            history: VecDeque::new(),
            solved: 0,
            warm_wins: 0,
            cold_wins: 0,
            ties: 0,
            skipped_solving: 0,
            warm_restarts: 0,
        }
    }

    /// Keeps the slot and returns it as the JSON to broadcast.
    pub fn record(&mut self, message: SlotMessage) -> String {
        self.solved += 1;
        match winner(&message.cold, &message.warm) {
            Winner::Warm => self.warm_wins += 1,
            Winner::Cold => self.cold_wins += 1,
            Winner::Tie => self.ties += 1,
        }
        let json = serde_json::to_string(&message).expect("serializable");
        self.history.push_back(message);
        while self.history.len() > HISTORY {
            self.history.pop_front();
        }
        json
    }

    fn hello(&self) -> String {
        json!({ "type": "hello", "config": self.config, "history": self.history }).to_string()
    }

    fn summary(&self) -> Value {
        let median = |mut values: Vec<f64>| -> Option<f64> {
            if values.is_empty() {
                return None;
            }
            values.sort_by(f64::total_cmp);
            Some(values[values.len() / 2])
        };
        let speedups = self
            .history
            .iter()
            .filter(|m| m.cold.best == m.warm.best)
            .filter_map(|m| Some(m.cold.best_ms? / m.warm.best_ms?.max(0.01)))
            .collect();
        let cuts = |pick: fn(&SlotMessage) -> Option<usize>| {
            median(self.history.iter().filter_map(|m| pick(m).map(|v| v as f64)).collect())
        };
        json!({
            "slots": self.solved,
            "warm_wins": self.warm_wins,
            "cold_wins": self.cold_wins,
            "ties": self.ties,
            "recent": self.history.len(),
            "median_speedup": median(speedups),
            "median_cut_cold": cuts(|m| m.cold.best),
            "median_cut_warm": cuts(|m| m.warm.best),
        })
    }
}

#[derive(Clone)]
struct App {
    shared: Arc<Mutex<Shared>>,
    live: broadcast::Sender<String>,
}

pub async fn status_loop(
    shared: Arc<Mutex<Shared>>,
    live: broadcast::Sender<String>,
    tips: watch::Receiver<(u64, u64)>,
) {
    let mut tick = tokio::time::interval(Duration::from_secs(5));
    loop {
        tick.tick().await;
        let (tip, skipped) = *tips.borrow();
        let message = {
            let shared = shared.lock().expect("lock");
            let last = shared.history.back().map_or(tip, |m| m.slot);
            json!({
                "type": "status",
                "rpc_slot": tip,
                "lag": tip.saturating_sub(last),
                "solved": shared.solved,
                "skipped": skipped + shared.skipped_solving,
                "warm_restarts": shared.warm_restarts,
            })
        };
        let _ = live.send(message.to_string());
    }
}

pub async fn serve(
    port: u16,
    shared: Arc<Mutex<Shared>>,
    live: broadcast::Sender<String>,
    instances: PathBuf,
) -> Result<()> {
    let app = Router::new()
        .route("/live", get(socket))
        .route("/api/summary", get(summary))
        .nest_service("/api/instances", ServeDir::new(instances))
        .with_state(App { shared, live });
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
    tracing::info!("serving on http://127.0.0.1:{port} (ws /live)");
    axum::serve(listener, app).await?;
    Ok(())
}

async fn summary(State(app): State<App>) -> Json<Value> {
    Json(app.shared.lock().expect("lock").summary())
}

async fn socket(upgrade: WebSocketUpgrade, State(app): State<App>) -> impl IntoResponse {
    upgrade.on_upgrade(move |socket| stream(socket, app))
}

async fn stream(mut socket: WebSocket, app: App) {
    // Subscribe before taking history so nothing falls between the two.
    let mut updates = app.live.subscribe();
    let hello = app.shared.lock().expect("lock").hello();
    if socket.send(Message::Text(hello.into())).await.is_err() {
        return;
    }
    loop {
        match updates.recv().await {
            Ok(message) => {
                if socket.send(Message::Text(message.into())).await.is_err() {
                    return;
                }
            }
            Err(broadcast::error::RecvError::Lagged(_)) => continue,
            Err(broadcast::error::RecvError::Closed) => return,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(best: Option<usize>, best_ms: Option<f64>) -> Run {
        Run { best, best_ms, ..Run::default() }
    }

    #[test]
    fn fewer_splits_beat_speed_and_speed_breaks_ties() {
        assert_eq!(winner(&run(Some(5), Some(1.0)), &run(Some(4), Some(90.0))), Winner::Warm);
        assert_eq!(winner(&run(Some(4), Some(50.0)), &run(Some(4), Some(10.0))), Winner::Warm);
        assert_eq!(winner(&run(Some(4), Some(10.0)), &run(None, None)), Winner::Cold);
        assert_eq!(winner(&run(Some(4), Some(10.0)), &run(Some(4), Some(10.0))), Winner::Tie);
    }
}
