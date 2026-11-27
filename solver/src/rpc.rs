//! Follows Solana over JSON-RPC: polls the confirmed slot and fetches each
//! new block's transactions, keeping only the accounts they write.

use std::time::Duration;

use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use tokio::sync::mpsc;

use crate::model::RawBlock;

const VOTE_PROGRAM: &str = "Vote111111111111111111111111111111111111111";
/// Fall this far behind the tip and the follower jumps ahead instead of
/// catching up, so the site stays live.
const MAX_LAG: u64 = 24;

pub struct Rpc {
    url: String,
    http: reqwest::Client,
}

impl Rpc {
    pub fn new(url: String) -> Self {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(20))
            .build()
            .expect("http client");
        Self { url, http }
    }

    async fn call(&self, method: &str, params: Value) -> Result<Value> {
        let body = json!({ "jsonrpc": "2.0", "id": 1, "method": method, "params": params });
        // Errors drop the URL: providers like Helius put the API key in it.
        let response: Value = self
            .http
            .post(&self.url)
            .json(&body)
            .send()
            .await
            .map_err(reqwest::Error::without_url)?
            .error_for_status()
            .map_err(reqwest::Error::without_url)?
            .json()
            .await
            .map_err(reqwest::Error::without_url)?;
        if let Some(error) = response.get("error") {
            bail!("{method}: {error}");
        }
        Ok(response["result"].clone())
    }

    pub async fn slot(&self) -> Result<u64> {
        self.call("getSlot", json!([{ "commitment": "confirmed" }]))
            .await?
            .as_u64()
            .context("getSlot returned no number")
    }

    /// `None` when the slot has no block (the leader skipped it).
    pub async fn block(&self, slot: u64) -> Result<Option<RawBlock>> {
        let params = json!([slot, {
            "encoding": "json",
            "transactionDetails": "accounts",
            "maxSupportedTransactionVersion": 1,
            "rewards": false,
            "commitment": "confirmed",
        }]);
        let result = match self.call("getBlock", params).await {
            Ok(result) => result,
            // -32007 skipped, -32009 missing in long-term storage
            Err(error) if error.to_string().contains("-3200") => return Ok(None),
            Err(error) => return Err(error),
        };
        Ok(Some(parse_block(slot, &result)))
    }
}

fn parse_block(slot: u64, result: &Value) -> RawBlock {
    let txs = result["transactions"]
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or_default()
        .iter()
        .filter_map(|tx| {
            let keys = tx["transaction"]["accountKeys"].as_array()?;
            if keys.iter().any(|key| key["pubkey"] == VOTE_PROGRAM) {
                return None;
            }
            let writes: Vec<String> = keys
                .iter()
                .filter(|key| key["writable"] == true)
                .filter_map(|key| key["pubkey"].as_str().map(str::to_owned))
                .collect();
            (!writes.is_empty()).then_some(writes)
        })
        .collect();
    RawBlock { slot, txs }
}

/// Sends every block from the tip onward. Reports the tip on `tips`.
pub async fn follow(
    rpc: Rpc,
    blocks: mpsc::Sender<RawBlock>,
    tips: tokio::sync::watch::Sender<(u64, u64)>,
) {
    let mut next: Option<u64> = None;
    let mut skipped = 0u64;
    loop {
        let tip = match rpc.slot().await {
            Ok(tip) => tip,
            Err(error) => {
                tracing::warn!("getSlot failed: {error:#}");
                tokio::time::sleep(Duration::from_secs(2)).await;
                continue;
            }
        };
        let mut slot = next.unwrap_or(tip);
        if tip.saturating_sub(slot) > MAX_LAG {
            skipped += tip - slot;
            slot = tip;
        }
        let _ = tips.send((tip, skipped));
        while slot <= tip {
            match rpc.block(slot).await {
                Ok(Some(block)) => {
                    if blocks.send(block).await.is_err() {
                        return;
                    }
                }
                Ok(None) => {}
                Err(error) => {
                    // Usually rate limiting or a block not yet available; retry
                    // this slot on the next round.
                    tracing::warn!("getBlock {slot} failed: {error:#}");
                    tokio::time::sleep(Duration::from_millis(800)).await;
                    break;
                }
            }
            slot += 1;
        }
        next = Some(slot);
        tokio::time::sleep(Duration::from_millis(250)).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_writable_accounts_and_drops_votes() {
        let result = json!({ "transactions": [
            { "transaction": { "accountKeys": [
                { "pubkey": "payer", "writable": true },
                { "pubkey": "pool", "writable": true },
                { "pubkey": "program", "writable": false },
            ]}},
            { "transaction": { "accountKeys": [
                { "pubkey": "validator", "writable": true },
                { "pubkey": VOTE_PROGRAM, "writable": false },
            ]}},
        ]});
        let block = parse_block(7, &result);
        assert_eq!(block.txs, vec![vec!["payer".to_string(), "pool".to_string()]]);
    }
}
