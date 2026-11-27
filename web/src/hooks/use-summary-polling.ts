import { useEffect } from 'react';
import { env } from '@/lib/env';
import { useSetSummary } from '@/stores/summary-store';
import { getSlots } from '@/stores/slot-store';
import { SummarySchema } from '@/types/api';

const EVERY_MS = 10_000;

// All-time totals from /api/summary, every 10 s. A failed or malformed
// response keeps the last good one; the headline falls back to the
// slots on the page until the first arrives.
export const useSummaryPolling = () => {
    const setSummary = useSetSummary();

    useEffect(() => {
        let controller: AbortController | null = null;

        const poll = async () => {
            controller?.abort();
            controller = new AbortController();
            try {
                const response = await fetch(`${env.API_ENDPOINT}/api/summary`, {
                    signal: controller.signal,
                });
                if (!response.ok) return;
                const result = SummarySchema.safeParse(await response.json());
                if (result.success)
                    setSummary(result.data, getSlots().at(-1)?.slot ?? null);
                else
                    console.warn(
                        '[summary] response does not match the contract',
                        result.error.issues,
                    );
            } catch {
                // Offline or aborted: try again on the next tick.
            }
        };

        poll();
        const timer = window.setInterval(poll, EVERY_MS);
        return () => {
            window.clearInterval(timer);
            controller?.abort();
        };
    }, [setSummary]);
};
