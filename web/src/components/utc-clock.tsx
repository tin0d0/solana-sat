import { useTicker } from '@/hooks/use-ticker';
import { formatClock } from '@/lib/format';
import { slotClock } from '@/lib/slot-clock';

// Wall time from the server's slot anchor, in UTC, the one clock the
// chain, the logs and the team share.
export const UtcClock = () => {
    useTicker(250);
    return <>{formatClock(slotClock.serverNow())}</>;
};
