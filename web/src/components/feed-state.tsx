import { Pulse } from '@/components/pulse';
import { useIsFresh } from '@/hooks/use-fresh';
import { useTicker } from '@/hooks/use-ticker';
import { plural } from '@/lib/format';
import {
    Connection,
    useConnection,
    useRetryAt,
    useStatus,
} from '@/stores/live-store';
import { useLatestSlot } from '@/stores/slot-store';
import { useSummary } from '@/stores/summary-store';

// Whether what the page shows is happening now: live, the solver has
// gone quiet, or we lost the connection.
export const FeedState = () => {
    const connection = useConnection();
    const status = useStatus();
    const retryAt = useRetryAt();
    const latest = useLatestSlot();
    // The same all-time count as the headline, once it has arrived.
    const solved = useSummary()?.slots ?? status?.solved;
    const now = useTicker(1000);
    const fresh = useIsFresh();

    if (connection !== Connection.OPEN) {
        const seconds = retryAt
            ? Math.max(0, Math.ceil((retryAt - now) / 1000))
            : 0;
        return (
            <>
                <Pulse live={false} />
                <span className="text-tx2">
                    {connection === Connection.CONNECTING
                        ? 'Connecting'
                        : 'Not live'}
                </span>
                {seconds > 0 && (
                    <span className="text-tx3">retry in {seconds} s</span>
                )}
            </>
        );
    }

    if (!latest) {
        return (
            <>
                <Pulse live={false} />
                <span className="text-tx2">Waiting for a slot</span>
            </>
        );
    }

    if (!fresh) {
        return (
            <>
                <Pulse live={false} />
                Stalled
                <span className="text-tx3">no new slot</span>
            </>
        );
    }

    return (
        <>
            <Pulse />
            Live
            <span className="text-tx2">
                {solved != null
                    ? `${plural(solved, 'slot', 'slots')} solved`
                    : 'Solana mainnet'}
            </span>
        </>
    );
};
