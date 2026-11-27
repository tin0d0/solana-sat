import { create } from 'zustand';
import type { Config, Status } from '@/types/api';

export const Connection = {
    CONNECTING: 0,
    OPEN: 1,
    RETRYING: 2,
} as const;
export type Connection = (typeof Connection)[keyof typeof Connection];

type LiveActions = {
    opened: () => void;
    closed: (retryAt: number) => void;
    setConfig: (config: Config) => void;
    setStatus: (status: Status) => void;
    setSlot: (slot: number) => void;
    // A live slot message (not history) arrived just now.
    heard: () => void;
};

type LiveStore = {
    connection: Connection;
    // performance.now() of the next reconnect attempt.
    retryAt: number | null;
    config: Config | null;
    status: Status | null;
    // Newest solved slot.
    slot: number | null;
    // performance.now() of the last live slot message; null until one
    // arrives after connecting, so a replayed history never reads as live.
    heardAt: number | null;
    actions: LiveActions;
};

const useLiveStore = create<LiveStore>((set) => ({
    connection: Connection.CONNECTING,
    retryAt: null,
    config: null,
    status: null,
    slot: null,
    heardAt: null,
    actions: {
        opened: () =>
            set({ connection: Connection.OPEN, retryAt: null, heardAt: null }),
        closed: (retryAt) => set({ connection: Connection.RETRYING, retryAt }),
        setConfig: (config) => set({ config }),
        setStatus: (status) => set({ status }),
        setSlot: (slot) => set({ slot }),
        heard: () => set({ heardAt: performance.now() }),
    },
}));

export const useConnection = () => useLiveStore((s) => s.connection);
export const useRetryAt = () => useLiveStore((s) => s.retryAt);
export const useConfig = () => useLiveStore((s) => s.config);
export const useStatus = () => useLiveStore((s) => s.status);
export const useSlot = () => useLiveStore((s) => s.slot);
export const useLiveActions = () => useLiveStore((s) => s.actions);
export const useHeardAt = () => useLiveStore((s) => s.heardAt);
