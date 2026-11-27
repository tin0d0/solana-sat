// A stand-in for the solver, for working on the page without it. It
// speaks docs/contract.md: the live feed on /live (hello, then a slot
// about every 400 ms and a status every 5 s) and HTTP under /api. The
// numbers are invented but shaped like the real thing: the warm solver
// usually finds the same or a smaller cut, sooner.
//
//   node mock/server.ts            # listens on 127.0.0.1:8820
//   MOCK_PORT=9000 node mock/server.ts

import { createServer } from 'node:http';
import { WebSocketServer } from 'ws';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { WebSocket } from 'ws';

type Run = {
    best: number | null;
    first_ms: number | null;
    best_ms: number | null;
    total_ms: number;
    proved: boolean;
    steps: number;
};

type Slot = {
    type: 'slot';
    slot: number;
    at: number;
    txs: number;
    window_txs: number;
    accounts: number;
    giant: number;
    carried: number;
    vars: number;
    clauses: number;
    cold: Run;
    warm: Run;
};

const PORT = Number(process.env.MOCK_PORT ?? 8820);
const SLOT_MS = 400;
const CONFIG = { threads: 4, window: 4, budget_ms: 300, epsilon: 0.1 };
const HISTORY = 300;

const between = (lo: number, hi: number) => lo + Math.random() * (hi - lo);
const round1 = (v: number) => Math.round(v * 10) / 10;
const clamp = (v: number, lo: number, hi: number) =>
    Math.min(hi, Math.max(lo, v));

// Slowly wandering state, so the figures have shape instead of noise.
let giant = 0.78;
let carried = 0.72;
let hardness = 1;
const recentTxs: number[] = [];

const run = (opt: number, warm: boolean): Run => {
    const budget = CONFIG.budget_ms;
    const fail = Math.random() < (warm ? 0.01 : 0.04) * hardness;
    if (fail)
        return {
            best: null,
            first_ms: null,
            best_ms: null,
            total_ms: budget,
            proved: false,
            steps: Math.round(between(1, 3)),
        };
    const first = warm ? between(1.2, 12) : between(18, 90) * hardness;
    const slack = warm ? between(0, 0.08) : between(0.02, 0.35);
    const best = Math.round(opt * (1 + slack));
    const reach = warm
        ? first + between(2, 140) * hardness * Math.random()
        : first + between(40, 220) * hardness;
    const bestMs = Math.min(budget - 2, reach);
    const proved =
        slack < 0.01 && Math.random() < (warm ? 0.55 : 0.25) / hardness;
    return {
        best,
        first_ms: round1(Math.min(first, bestMs)),
        best_ms: round1(bestMs),
        total_ms: proved ? round1(bestMs + between(1, 30)) : budget,
        proved,
        steps: Math.round(between(warm ? 2 : 4, warm ? 7 : 12)),
    };
};

const makeSlot = (slot: number, at: number): Slot => {
    giant = clamp(giant + between(-0.02, 0.02), 0.55, 0.95);
    carried = clamp(carried + between(-0.025, 0.025), 0.5, 0.9);
    hardness = clamp(hardness + between(-0.05, 0.05), 0.7, 1.4);
    const txs = Math.round(between(380, 880));
    recentTxs.push(txs);
    if (recentTxs.length > CONFIG.window) recentTxs.shift();
    const windowTxs = recentTxs.reduce((a, b) => a + b, 0);
    const accounts = Math.round(windowTxs * between(2.4, 3));
    const opt = Math.round(windowTxs * giant * between(0.45, 0.6));
    let cold = run(opt, false);
    let warm = run(opt, true);
    // Now and then the warm solver loses: its carried state led it astray.
    if (Math.random() < 0.3) [cold, warm] = [warm, cold];
    // Often both land on the same cut; then only time separates them.
    if (cold.best != null && warm.best != null && Math.random() < 0.35)
        cold = { ...cold, best: warm.best };
    return {
        type: 'slot',
        slot,
        at,
        txs,
        window_txs: windowTxs,
        accounts,
        giant: Math.round(giant * 1000) / 1000,
        carried: Math.round(carried * 1000) / 1000,
        vars: accounts * CONFIG.threads + Math.round(windowTxs * 1.3),
        clauses: Math.round(accounts * 16.5 + windowTxs * 8),
        cold,
        warm,
    };
};

// History: the last 300 solved slots, a few skipped under load.
const GENESIS = 474_288_804;
const start = Date.now() - HISTORY * SLOT_MS;
let chainSlot = GENESIS;
const history: Slot[] = [];
for (let k = 0; k < HISTORY; k++) {
    chainSlot += 1;
    if (Math.random() < 0.02) continue;
    history.push(makeSlot(chainSlot, start + k * SLOT_MS + 320));
}

let solved = history.length;
let skipped = 4;
const warmRestarts = 1;

const clients = new Set<WebSocket>();
const broadcast = (message: unknown) => {
    const data = JSON.stringify(message);
    for (const client of clients) client.send(data);
};

const status = () => ({
    type: 'status',
    rpc_slot: chainSlot + Math.round(between(1, 3)),
    lag: Math.round(between(1, 4)),
    solved,
    skipped,
    warm_restarts: warmRestarts,
});

setInterval(() => {
    chainSlot += 1;
    if (Math.random() < 0.02) {
        skipped += 1;
        return;
    }
    const slot = makeSlot(chainSlot, Date.now());
    history.push(slot);
    count(slot);
    if (history.length > HISTORY) history.shift();
    solved += 1;
    broadcast(slot);
}, SLOT_MS);

setInterval(() => broadcast(status()), 5_000);

type Outcome = 'warm' | 'cold' | 'tie';

const outcomeOf = ({ cold: c, warm: w }: Slot): Outcome => {
    const better = (a: Run, b: Run) =>
        a.best != null &&
        (b.best == null ||
            a.best < b.best ||
            (a.best === b.best && (a.best_ms ?? 0) < (b.best_ms ?? 0)));
    if (better(w, c)) return 'warm';
    if (better(c, w)) return 'cold';
    return 'tie';
};

// All-time counts, kept as slots are solved, as the real solver does.
const totals = { warm: 0, cold: 0, tie: 0 };
const count = (slot: Slot) => {
    totals[outcomeOf(slot)] += 1;
};
for (const slot of history) count(slot);

const median = (values: number[]) => {
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b);
    const mid = sorted.length >> 1;
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
};

// docs/contract.md: counts all time, medians over the last 300 slots,
// the speedup only where both found the same cut.
const summary = () => {
    const same = history.filter(
        (s) =>
            s.cold.best != null &&
            s.cold.best === s.warm.best &&
            s.cold.best_ms != null &&
            s.warm.best_ms
    );
    return {
        slots: totals.warm + totals.cold + totals.tie,
        warm_wins: totals.warm,
        cold_wins: totals.cold,
        ties: totals.tie,
        recent: history.length,
        median_speedup: median(
            same.map((s) => (s.cold.best_ms ?? 0) / (s.warm.best_ms ?? 1)),
        ),
        median_cut_cold: median(
            history.flatMap((s) => (s.cold.best == null ? [] : [s.cold.best])),
        ),
        median_cut_warm: median(
            history.flatMap((s) => (s.warm.best == null ? [] : [s.warm.best])),
        ),
    };
};

// A tiny instance in the 2022 WCNF format: `h` hard clauses, then one
// weight-1 soft clause per transaction (cost = split transactions).
const wcnf = (slot: number) => {
    const lines = [`c incremental-sat mock instance for slot ${slot}`];
    for (let k = 0; k < 6; k++) {
        const a = 1 + ((slot + k) % 12);
        const b = 1 + ((slot + 3 * k + 5) % 12);
        lines.push(`h ${a} -${b} 0`);
    }
    for (let k = 0; k < 4; k++) lines.push(`1 -${13 + k} 0`);
    return lines.join('\n') + '\n';
};

const handle = (req: IncomingMessage, res: ServerResponse) => {
    const url = new URL(req.url ?? '/', 'http://localhost');
    if (url.pathname === '/api/summary') {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify(summary()));
        return;
    }
    const instance = url.pathname.match(/^\/api\/instances\/(\d+)\.wcnf$/);
    if (instance) {
        res.writeHead(200, {
            'content-type': 'text/plain',
            'content-disposition': `attachment; filename="${instance[1]}.wcnf"`,
        });
        res.end(wcnf(Number(instance[1])));
        return;
    }
    res.writeHead(404, { 'content-type': 'text/plain' });
    res.end('not found\n');
};

const server = createServer(handle);
const wss = new WebSocketServer({ server, path: '/live' });

wss.on('connection', (socket) => {
    clients.add(socket);
    socket.send(JSON.stringify({ type: 'hello', config: CONFIG, history }));
    socket.send(JSON.stringify(status()));
    socket.on('close', () => clients.delete(socket));
});

server.listen(PORT, '127.0.0.1', () => {
    console.log(`mock solver on http://127.0.0.1:${PORT} (ws /live, http /api)`);
});
