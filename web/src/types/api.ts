import { z } from 'zod';

// The live wire contract, docs/contract.md. Parsed at the socket so the
// rest of the page only ever sees well-formed messages.

export const RunSchema = z.object({
    // Fewest split transactions found within budget; null = no solution.
    best: z.number().nullable(),
    first_ms: z.number().nullable(),
    best_ms: z.number().nullable(),
    total_ms: z.number(),
    // `best` proved optimal: the next tighter bound came back UNSAT.
    proved: z.boolean(),
    steps: z.number(),
});
export type Run = z.infer<typeof RunSchema>;

export const SlotSchema = z.object({
    type: z.literal('slot'),
    slot: z.number(),
    at: z.number(),
    txs: z.number(),
    window_txs: z.number(),
    accounts: z.number(),
    giant: z.number(),
    carried: z.number(),
    vars: z.number(),
    clauses: z.number(),
    cold: RunSchema,
    warm: RunSchema,
});
export type Slot = z.infer<typeof SlotSchema>;

export const ConfigSchema = z.object({
    threads: z.number(),
    window: z.number(),
    budget_ms: z.number(),
    epsilon: z.number(),
});
export type Config = z.infer<typeof ConfigSchema>;

export const HelloSchema = z.object({
    type: z.literal('hello'),
    config: ConfigSchema,
    history: z.array(SlotSchema),
});
export type Hello = z.infer<typeof HelloSchema>;

export const StatusSchema = z.object({
    type: z.literal('status'),
    rpc_slot: z.number(),
    lag: z.number(),
    solved: z.number(),
    skipped: z.number(),
    warm_restarts: z.number(),
});
export type Status = z.infer<typeof StatusSchema>;

export const LiveMessageSchema = z.discriminatedUnion('type', [
    HelloSchema,
    SlotSchema,
    StatusSchema,
]);
export type LiveMessage = z.infer<typeof LiveMessageSchema>;

// GET /api/summary. Counts are all time; the medians cover the last 300
// slots, and the speedup only slots where both solvers found the same
// cut (null until there is one).
export const SummarySchema = z.object({
    slots: z.number(),
    warm_wins: z.number(),
    cold_wins: z.number(),
    ties: z.number(),
    recent: z.number(),
    median_speedup: z.number().nullable(),
    median_cut_cold: z.number().nullable(),
    median_cut_warm: z.number().nullable(),
});
export type Summary = z.infer<typeof SummarySchema>;
