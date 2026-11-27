//! Blocks, the sliding window over them, and the statistics the site shows
//! about each window.

use std::collections::{HashMap, HashSet, VecDeque};

use serde::{Deserialize, Serialize};

/// An account, interned to a small integer the first time it is seen.
pub type AccountId = u32;

/// One non-vote transaction, reduced to what scheduling cares about: the
/// accounts it writes. The first entry is the fee payer.
#[derive(Clone, Debug)]
pub struct Tx {
    pub writes: Vec<AccountId>,
}

impl Tx {
    pub fn payer(&self) -> AccountId {
        self.writes[0]
    }
}

#[derive(Clone, Debug)]
pub struct Block {
    pub slot: u64,
    pub txs: Vec<Tx>,
}

/// A block as recorded to disk, with account addresses rather than ids, so
/// recordings replay on any run.
#[derive(Serialize, Deserialize)]
pub struct RawBlock {
    pub slot: u64,
    pub txs: Vec<Vec<String>>,
}

/// Turns account addresses into ids. Grows for the life of the process.
#[derive(Default)]
pub struct Interner {
    ids: HashMap<String, AccountId>,
}

impl Interner {
    pub fn id(&mut self, address: &str) -> AccountId {
        if let Some(&id) = self.ids.get(address) {
            return id;
        }
        let id = self.ids.len() as AccountId;
        self.ids.insert(address.to_owned(), id);
        id
    }

    pub fn block(&mut self, raw: &RawBlock) -> Block {
        let txs = raw
            .txs
            .iter()
            .filter(|writes| !writes.is_empty())
            .map(|writes| {
                let mut ids: Vec<AccountId> = Vec::with_capacity(writes.len());
                for address in writes {
                    let id = self.id(address);
                    // Keep the fee payer first; drop repeats.
                    if !ids.contains(&id) {
                        ids.push(id);
                    }
                }
                Tx { writes: ids }
            })
            .collect();
        Block {
            slot: raw.slot,
            txs,
        }
    }
}

/// The last `size` blocks.
pub struct Window {
    pub size: usize,
    pub blocks: VecDeque<Block>,
    previous_accounts: HashSet<AccountId>,
}

/// What the site shows about a window besides the solver runs.
#[derive(Clone, Debug, Serialize)]
pub struct WindowStats {
    pub txs: usize,
    pub window_txs: usize,
    pub accounts: usize,
    pub giant: f64,
    pub carried: f64,
}

impl Window {
    pub fn new(size: usize) -> Self {
        Self {
            size,
            blocks: VecDeque::new(),
            previous_accounts: HashSet::new(),
        }
    }

    /// Adds a block and returns the blocks that fell out of the window.
    pub fn push(&mut self, block: Block) -> Vec<Block> {
        self.previous_accounts = self.accounts();
        self.blocks.push_back(block);
        let mut retired = Vec::new();
        while self.blocks.len() > self.size {
            retired.extend(self.blocks.pop_front());
        }
        retired
    }

    pub fn txs(&self) -> impl Iterator<Item = &Tx> {
        self.blocks.iter().flat_map(|block| block.txs.iter())
    }

    pub fn accounts(&self) -> HashSet<AccountId> {
        self.txs().flat_map(|tx| tx.writes.iter().copied()).collect()
    }

    pub fn stats(&self) -> WindowStats {
        let accounts = self.accounts();
        let window_txs = self.txs().count();
        let carried = if accounts.is_empty() {
            0.0
        } else {
            accounts
                .iter()
                .filter(|account| self.previous_accounts.contains(account))
                .count() as f64
                / accounts.len() as f64
        };
        WindowStats {
            txs: self.blocks.back().map_or(0, |block| block.txs.len()),
            window_txs,
            accounts: accounts.len(),
            giant: self.giant_share(window_txs),
            carried,
        }
    }

    /// Share of the window's transactions in its largest conflict component,
    /// where two transactions conflict when they write a common account.
    fn giant_share(&self, window_txs: usize) -> f64 {
        if window_txs == 0 {
            return 0.0;
        }
        let mut parent: HashMap<AccountId, AccountId> = HashMap::new();
        fn find(parent: &mut HashMap<AccountId, AccountId>, x: AccountId) -> AccountId {
            let mut root = x;
            while let Some(&up) = parent.get(&root) {
                if up == root {
                    break;
                }
                root = up;
            }
            let mut node = x;
            while node != root {
                let up = parent[&node];
                parent.insert(node, root);
                node = up;
            }
            root
        }
        for tx in self.txs() {
            let first = tx.writes[0];
            parent.entry(first).or_insert(first);
            let a = find(&mut parent, first);
            for &account in &tx.writes[1..] {
                parent.entry(account).or_insert(account);
                let b = find(&mut parent, account);
                if a != b {
                    parent.insert(b, a);
                }
            }
        }
        let mut sizes: HashMap<AccountId, usize> = HashMap::new();
        for tx in self.txs() {
            let root = find(&mut parent, tx.writes[0]);
            *sizes.entry(root).or_default() += 1;
        }
        *sizes.values().max().unwrap_or(&0) as f64 / window_txs as f64
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn raw(slot: u64, txs: &[&[&str]]) -> RawBlock {
        RawBlock {
            slot,
            txs: txs
                .iter()
                .map(|tx| tx.iter().map(|s| s.to_string()).collect())
                .collect(),
        }
    }

    #[test]
    fn window_retires_old_blocks_and_measures_overlap() {
        let mut interner = Interner::default();
        let mut window = Window::new(2);
        window.push(interner.block(&raw(1, &[&["a", "b"], &["c"]])));
        window.push(interner.block(&raw(2, &[&["b", "d"]])));
        let retired = window.push(interner.block(&raw(3, &[&["d", "e"]])));
        assert_eq!(retired.len(), 1);
        assert_eq!(retired[0].slot, 1);
        let stats = window.stats();
        assert_eq!(stats.window_txs, 2);
        assert_eq!(stats.accounts, 3); // b, d, e
        // Previous window {a,b,c,d}: b and d carried over out of b, d, e.
        assert!((stats.carried - 2.0 / 3.0).abs() < 1e-9);
        // b-d and d-e chain both txs into one component.
        assert!((stats.giant - 1.0).abs() < 1e-9);
    }

    #[test]
    fn interner_keeps_payer_first_and_drops_repeats() {
        let mut interner = Interner::default();
        let block = interner.block(&raw(1, &[&["p", "x", "p", "x"]]));
        assert_eq!(block.txs[0].writes.len(), 2);
        assert_eq!(block.txs[0].payer(), interner.id("p"));
    }
}
