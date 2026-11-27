import { useEffect } from 'react';
import { env } from '@/lib/env';
import { connectLive } from '@/lib/live-socket';
import { slotClock } from '@/lib/slot-clock';
import { useLiveActions } from '@/stores/live-store';
import { useSlotActions } from '@/stores/slot-store';
import type { LiveMessage, Slot } from '@/types/api';

// The contract carries no slot length, so it is measured from the feed:
// the median of server time per slot across recent messages.
const slotMsOf = (slots: Slot[]) => {
    const rates: number[] = [];
    for (let k = 1; k < slots.length; k++) {
        const ds = slots[k].slot - slots[k - 1].slot;
        const dt = slots[k].at - slots[k - 1].at;
        if (ds > 0 && dt > 0) rates.push(dt / ds);
    }
    if (rates.length < 4) return null;
    rates.sort((a, b) => a - b);
    const ms = rates[rates.length >> 1];
    return Math.min(800, Math.max(250, ms));
};

const RATE_SAMPLE = 40;

// Owns the one websocket for the page and fans its messages out to the
// stores and the slot clock.
export const useLiveFeed = () => {
    const live = useLiveActions();
    const slots = useSlotActions();

    useEffect(() => {
        let recent: Slot[] = [];

        const anchor = (slot: Slot) => {
            recent.push(slot);
            if (recent.length > RATE_SAMPLE) recent = recent.slice(-RATE_SAMPLE);
            const ms = slotMsOf(recent);
            if (ms) slotClock.setSlotMs(ms);
            slotClock.set(slot.slot, slot.at);
            live.setSlot(slot.slot);
        };

        const handle = (message: LiveMessage) => {
            if (message.type === 'hello') {
                live.setConfig(message.config);
                slots.reset(message.history);
                recent = message.history.slice(-RATE_SAMPLE);
                const last = message.history.at(-1);
                if (last) anchor(last);
                return;
            }
            if (message.type === 'slot') {
                slots.push(message);
                live.heard();
                anchor(message);
                return;
            }
            live.setStatus(message);
        };

        return connectLive(env.LIVE_ENDPOINT, {
            onOpen: live.opened,
            onMessage: handle,
            onClose: live.closed,
        });
    }, [live, slots]);
};
