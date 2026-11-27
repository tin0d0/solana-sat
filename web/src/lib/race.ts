import type { Run, Slot } from '@/types/api';

// Who won a slot, and the window statistics the headline band shows.
// The rule is the contract's: warm wins when its `best` is lower, or
// equal and reached sooner.

export const Outcome = {
    WARM: 'warm',
    COLD: 'cold',
    TIE: 'tie',
} as const;
export type Outcome = (typeof Outcome)[keyof typeof Outcome];

const better = (a: Run, b: Run) => {
    if (a.best == null) return false;
    if (b.best == null) return true;
    if (a.best !== b.best) return a.best < b.best;
    if (a.best_ms == null || b.best_ms == null) return false;
    return a.best_ms < b.best_ms;
};

export const outcomeOf = (slot: Slot): Outcome => {
    if (better(slot.warm, slot.cold)) return Outcome.WARM;
    if (better(slot.cold, slot.warm)) return Outcome.COLD;
    return Outcome.TIE;
};

export const median = (values: number[]) => {
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b);
    const mid = sorted.length >> 1;
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
};

// Cold time over warm time to reach each one's best; above 1 means warm
// got there faster. Only meaningful when both reached the same cut, so
// the window median (like /api/summary's) counts only those slots.
export const speedupOf = (slot: Slot) => {
    const cold = slot.cold.best_ms;
    const warm = slot.warm.best_ms;
    if (cold == null || warm == null || warm <= 0) return null;
    return cold / warm;
};

export type WindowStats = {
    slots: number;
    warmWins: number;
    coldWins: number;
    ties: number;
    winRate: number | null;
    speedup: number | null;
    coldCut: number | null;
    warmCut: number | null;
};

export const statsOf = (slots: Slot[]): WindowStats => {
    let warmWins = 0;
    let coldWins = 0;
    let ties = 0;
    const speedups: number[] = [];
    const coldCuts: number[] = [];
    const warmCuts: number[] = [];
    for (const slot of slots) {
        const outcome = outcomeOf(slot);
        if (outcome === Outcome.WARM) warmWins += 1;
        else if (outcome === Outcome.COLD) coldWins += 1;
        else ties += 1;
        const speedup = speedupOf(slot);
        if (speedup != null && slot.cold.best === slot.warm.best)
            speedups.push(speedup);
        if (slot.cold.best != null) coldCuts.push(slot.cold.best);
        if (slot.warm.best != null) warmCuts.push(slot.warm.best);
    }
    return {
        slots: slots.length,
        warmWins,
        coldWins,
        ties,
        winRate: slots.length ? warmWins / slots.length : null,
        speedup: median(speedups),
        coldCut: median(coldCuts),
        warmCut: median(warmCuts),
    };
};
