// Solana slots have a target length but run faster or slower than it;
// the backend measures the real length (`slot_ms`, about 216 ms on
// mainnet) and sends the newest slot with the server time it is true
// at. Between messages the clock extrapolates locally so the stream
// moves every frame instead of jumping once per slot.

// Only until the first status arrives with the measured length.
const FALLBACK_SLOT_MS = 400;

// Re-anchoring by more than this snaps instead of easing (first anchor,
// reconnect, or a feed sample that moved the extrapolation a lot).
const SNAP_SLOTS = 4;
// Without a fresh anchor the clock stops about a second past the last
// one, so a dead connection freezes the stream instead of inventing
// slots.
const COAST_MS = 1_000;

type Anchor = { slot: number; at: number; local: number };

export class SlotClock {
    private anchor: Anchor | null = null;
    // The displayed line: slot `base` at local time `baseLocal`.
    private base = 0;
    private baseLocal = 0;
    private length = FALLBACK_SLOT_MS;

    get ready() {
        return this.anchor !== null;
    }

    // Milliseconds per slot, as measured by the backend.
    get slotMs() {
        return this.length;
    }

    setSlotMs(ms: number, local = performance.now()) {
        if (!(ms > 0) || ms === this.length) return;
        // Re-base at the current value so a new rate bends the line
        // instead of jumping it.
        this.base = this.now(local);
        this.baseLocal = local;
        this.length = ms;
    }

    set(slot: number, at: number, local = performance.now()) {
        const shown = this.anchor ? this.now(local) : slot;
        const error = slot - shown;
        this.anchor = { slot, at, local };
        this.baseLocal = local;
        // Small corrections are eased in a quarter at a time so network
        // jitter never shows as a stutter.
        this.base = Math.abs(error) > SNAP_SLOTS ? slot : shown + error * 0.25;
    }

    // The current slot as a float, for drawing.
    now(local = performance.now()) {
        if (!this.anchor) return 0;
        const value = this.base + (local - this.baseLocal) / this.length;
        if (local - this.anchor.local <= COAST_MS) return value;
        return Math.min(value, this.anchor.slot + COAST_MS / this.length);
    }

    // Where a server timestamp falls on the slot axis.
    slotOf(serverMs: number) {
        if (!this.anchor) return null;
        return this.anchor.slot + (serverMs - this.anchor.at) / this.length;
    }

    // Server wall time now, estimated from the last anchor.
    serverNow(local = performance.now()) {
        if (!this.anchor) return Date.now();
        return this.anchor.at + (local - this.anchor.local);
    }
}

export const slotClock = new SlotClock();
