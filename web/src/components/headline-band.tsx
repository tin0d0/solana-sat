import { Placeholder } from '@/components/placeholder';
import { Reveal } from '@/components/reveal';
import { comma, formatPct, formatRatio, plural } from '@/lib/format';
import { statsOf } from '@/lib/race';
import { useStatus } from '@/stores/live-store';
import { useSummary, useSummaryAsOf } from '@/stores/summary-store';
import { useHistoryEnd, useSlots } from '@/stores/slot-store';
import { useMemo } from 'react';
import type { ReactNode } from 'react';

type StatProps = {
    label: string;
    note: ReactNode;
    accent?: boolean;
    children: ReactNode;
};

const Stat = ({ label, note, accent, children }: StatProps) => (
    <Reveal className="col-span-3 flex flex-col gap-2 border-l border-line py-6 pl-5 first:border-l-0 first:pl-0 max-md:col-span-1 max-md:border-l-0 max-md:border-t max-md:py-4 max-md:pl-0 max-md:first:border-t-0">
        <span className="eyebrow">{label}</span>
        <span
            className={`figure text-[clamp(28px,3vw,40px)] leading-none font-medium tracking-[-0.03em] ${accent ? 'text-sig' : 'text-tx'}`}
        >
            {children}
        </span>
        <span className="text-[12px] text-tx3">{note}</span>
    </Reveal>
);

const Cut = ({ cold, warm }: { cold: number | null; warm: number | null }) =>
    cold == null || warm == null ? (
        <Placeholder />
    ) : (
        <>
            {comma(cold)}
            <span className="text-tx3"> / </span>
            <span className="text-sig">{comma(warm)}</span>
        </>
    );

// Under the stream: the race so far. Counts are all time from
// /api/summary; until it arrives, the slots on the page stand in.
export const HeadlineBand = () => {
    const slots = useSlots();
    const status = useStatus();
    const summary = useSummary();
    const local = useMemo(() => statsOf(slots), [slots]);

    const counts = summary
        ? {
              slots: summary.slots,
              warm: summary.warm_wins,
              ties: summary.ties,
              cold: summary.cold_wins,
              scope: 'all time',
          }
        : {
              slots: local.slots,
              warm: local.warmWins,
              ties: local.ties,
              cold: local.coldWins,
              scope: `last ${comma(local.slots)} slots`,
          };
    const recent = summary
        ? `last ${comma(summary.recent)} slots`
        : `last ${comma(local.slots)} slots`;
    const speedup = summary ? summary.median_speedup : local.speedup;
    // The summary gives the median, not how many slots it covers; count
    // the equal-cut slots among the same N it was computed over, which
    // end at the newest slot when it arrived (it can be 10 s old).
    // A summary fetched before the hello has no slot to anchor on; the
    // hello's history is the same server window, so it stands in.
    const historyEnd = useHistoryEnd();
    const asOf = useSummaryAsOf() ?? historyEnd;
    const span = summary ? summary.recent : local.slots;
    const equal = useMemo(
        () =>
            slots
                .filter((s) => asOf == null || s.slot <= asOf)
                .slice(-span)
                .filter(
                    (s) => s.cold.best != null && s.cold.best === s.warm.best,
                ).length,
        [slots, span, asOf],
    );
    const coldCut = summary ? summary.median_cut_cold : local.coldCut;
    const warmCut = summary ? summary.median_cut_warm : local.warmCut;
    const loaded = summary != null || local.slots > 0;

    return (
        <div className="grid grid-cols-12 gap-x-6 border-b border-line max-md:grid-cols-1">
            <Stat
                label="Warm win rate"
                accent
                note={
                    <>
                        {comma(counts.warm)} warm, {comma(counts.ties)} tied,{' '}
                        {comma(counts.cold)} cold, {counts.scope}
                    </>
                }
            >
                {counts.slots ? (
                    formatPct(counts.warm / counts.slots)
                ) : (
                    <Placeholder />
                )}
            </Stat>
            <Stat
                label="Median speedup"
                note={`cold time over warm time, on slots with equal cuts (${comma(equal)} of ${comma(span)})`}
            >
                {speedup != null ? (
                    formatRatio(speedup)
                ) : loaded ? (
                    <span className="text-tx3">—</span>
                ) : (
                    <Placeholder />
                )}
            </Stat>
            <Stat
                label="Median cut"
                note={`transactions split, cold vs warm, ${recent}`}
            >
                <Cut cold={coldCut} warm={warmCut} />
            </Stat>
            <Stat
                label="Slots solved"
                note={
                    status
                        ? `all time; ${comma(status.skipped)} skipped under load, ${plural(status.warm_restarts, 'warm restart', 'warm restarts')}`
                        : 'all time'
                }
            >
                {summary ? (
                    comma(summary.slots)
                ) : status ? (
                    comma(status.solved)
                ) : (
                    <Placeholder />
                )}
            </Stat>
        </div>
    );
};
