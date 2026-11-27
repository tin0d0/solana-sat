import { LiveMessageSchema } from '@/types/api';
import type { LiveMessage } from '@/types/api';

// The live feed: one websocket, the server pushes, the client listens.
// Reconnects with capped exponential backoff and treats a silent socket
// as dead, because a half-open TCP connection can stay "open" for
// minutes while delivering nothing.

const BACKOFF_BASE_MS = 500;
const BACKOFF_CAP_MS = 10_000;
// Slots arrive several times a second and status every 5 s; nothing for this long
// means the connection is gone even if the socket has not noticed.
const SILENCE_MS = 6_000;

type LiveHandlers = {
    onOpen: () => void;
    onMessage: (message: LiveMessage) => void;
    onClose: (retryAt: number) => void;
};

const backoff = (attempt: number) => {
    const delay = Math.min(BACKOFF_CAP_MS, BACKOFF_BASE_MS * 2 ** attempt);
    // Jitter keeps a fleet of open dashboards from reconnecting in lockstep
    // after a backend restart.
    return delay * (0.75 + Math.random() * 0.5);
};

const json = (data: string): unknown => {
    try {
        return JSON.parse(data);
    } catch {
        return null;
    }
};

const parse = (data: unknown) => {
    if (typeof data !== 'string') return null;
    const result = LiveMessageSchema.safeParse(json(data));
    if (result.success) return result.data;
    console.warn(
        '[live] message does not match the contract',
        result.error.issues,
    );
    return null;
};

export const connectLive = (url: string, handlers: LiveHandlers) => {
    let socket: WebSocket | null = null;
    let attempt = 0;
    let retryTimer = 0;
    let silenceTimer = 0;
    let stopped = false;

    const watchSilence = () => {
        window.clearTimeout(silenceTimer);
        silenceTimer = window.setTimeout(
            () => socket?.close(4000, 'silent'),
            SILENCE_MS,
        );
    };

    const scheduleRetry = () => {
        if (stopped) return;
        const delay = backoff(attempt);
        attempt += 1;
        handlers.onClose(performance.now() + delay);
        retryTimer = window.setTimeout(open, delay);
    };

    const open = () => {
        socket = new WebSocket(url);
        socket.onopen = () => {
            attempt = 0;
            watchSilence();
            handlers.onOpen();
        };
        socket.onmessage = (event) => {
            watchSilence();
            const message = parse(event.data);
            if (message) handlers.onMessage(message);
        };
        socket.onclose = () => {
            window.clearTimeout(silenceTimer);
            socket = null;
            scheduleRetry();
        };
    };

    open();

    return () => {
        stopped = true;
        window.clearTimeout(retryTimer);
        window.clearTimeout(silenceTimer);
        socket?.close(1000, 'done');
    };
};
