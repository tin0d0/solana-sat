import { useTicker } from '@/hooks/use-ticker';
import { Connection, useConnection, useHeardAt } from '@/stores/live-store';

// No live slot for this long reads as stalled, even with the socket up
// (a replay that ran out, a solver stuck on a slot).
export const STALE_MS = 5_000;

// Whether the page is showing what happens now: the socket is up and a
// live slot (not the hello's history) arrived recently. Measured on the
// local clock, so server clock skew never matters. Everything that says
// "live" reads this.
export const useIsFresh = () => {
    const now = useTicker(1000);
    const connection = useConnection();
    const heardAt = useHeardAt();
    if (connection !== Connection.OPEN || heardAt == null) return false;
    return now - heardAt <= STALE_MS;
};
