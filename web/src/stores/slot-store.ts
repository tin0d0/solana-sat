import { create } from 'zustand';
import type { Slot } from '@/types/api';

// Every solved slot the page has seen, oldest first. The hello carries
// the last 300; live slots append. Kept short enough that the figures
// recompute cheaply on every slot.
const KEEP = 600;

type SlotActions = {
    reset: (history: Slot[]) => void;
    push: (slot: Slot) => void;
};

type SlotStore = {
    slots: Slot[];
    // Last slot of the hello's history: where the server's own window
    // ended when this page connected.
    historyEnd: number | null;
    actions: SlotActions;
};

const useSlotStore = create<SlotStore>((set) => ({
    slots: [],
    historyEnd: null,
    actions: {
        reset: (history) =>
            set({
                historyEnd: history.length
                    ? Math.max(...history.map((s) => s.slot))
                    : null,
                slots: [...history]
                    .sort((a, b) => a.slot - b.slot)
                    .slice(-KEEP),
            }),
        push: (slot) =>
            set(({ slots }) => {
                const last = slots.at(-1);
                // Out of order or repeated: replace in place.
                if (last && slot.slot <= last.slot) {
                    const next = slots.filter((s) => s.slot !== slot.slot);
                    next.push(slot);
                    next.sort((a, b) => a.slot - b.slot);
                    return { slots: next.slice(-KEEP) };
                }
                const next = slots.length >= KEEP ? slots.slice(1) : [...slots];
                next.push(slot);
                return { slots: next };
            }),
    },
}));

export const useSlots = () => useSlotStore((s) => s.slots);
export const useLatestSlot = () => useSlotStore((s) => s.slots.at(-1) ?? null);
export const useSlotActions = () => useSlotStore((s) => s.actions);
export const useHistoryEnd = () => useSlotStore((s) => s.historyEnd);
export const getSlots = () => useSlotStore.getState().slots;
