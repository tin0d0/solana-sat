import { TooltipRow as Row } from '@/components/tooltip-row';
import { comma, formatClock, formatMs, formatPct, formatRatio } from '@/lib/format';
import { Outcome, outcomeOf, speedupOf } from '@/lib/race';
import { cn } from '@/lib/utils';
import type { Run, Slot } from '@/types/api';

export type TooltipState = {
    slot: Slot;
    left: number;
    top: number;
    visible: boolean;
};

type StreamTooltipProps = {
    state: TooltipState | null;
};

const VERDICT: Record<Outcome, string> = {
    [Outcome.WARM]: 'Warm wins',
    [Outcome.COLD]: 'Cold wins',
    [Outcome.TIE]: 'Tie',
};

const cut = (run: Run) => (run.best == null ? 'none' : comma(run.best));

const RUN_ROWS: Array<[string, (run: Run) => string]> = [
    ['Best cut', cut],
    ['Proved optimal', (run) => (run.proved ? 'yes' : 'no')],
    ['First solution', (run) => formatMs(run.first_ms)],
    ['Reached best', (run) => formatMs(run.best_ms)],
    ['Total', (run) => formatMs(run.total_ms)],
    ['SAT calls', (run) => String(run.steps)],
];

// The detail card for the slot under the pointer: every field of it.
// Stays mounted so it can fade out holding its last content.
export const StreamTooltip = ({ state }: StreamTooltipProps) => {
    if (!state) return null;
    const { slot } = state;
    const outcome = outcomeOf(slot);

    return (
        <div
            className={cn(
                'pointer-events-none absolute z-[5] w-[248px] rounded-[4px] border border-line2 bg-raised px-3 py-[10px] text-[12px] transition-[opacity,transform] duration-[120ms]',
                state.visible
                    ? 'translate-y-0 opacity-100'
                    : 'translate-y-1 opacity-0',
            )}
            style={{ left: state.left, top: state.top }}
        >
            <div className="mb-[6px] flex justify-between font-medium">
                <span className="figure">Slot {comma(slot.slot)}</span>
                <span
                    className={cn(
                        outcome === Outcome.WARM ? 'text-sig' : 'text-tx2',
                    )}
                >
                    {VERDICT[outcome]}
                </span>
            </div>
            <div className="grid grid-cols-[1fr_auto_auto] gap-x-4 border-b border-line pb-[6px]">
                <span />
                <span className="eyebrow text-right">Cold</span>
                <span className="eyebrow text-right text-sig">Warm</span>
                {RUN_ROWS.map(([label, value]) => (
                    <div key={label} className="contents">
                        <span className="py-[2px] text-tx3">{label}</span>
                        <span className="figure py-[2px] text-right">
                            {value(slot.cold)}
                        </span>
                        <span className="figure py-[2px] text-right text-sig">
                            {value(slot.warm)}
                        </span>
                    </div>
                ))}
            </div>
            <div className="pt-[6px]">
                <Row label="Speedup">
                    <span className="figure">{formatRatio(speedupOf(slot))}</span>
                </Row>
                <Row label="Transactions">
                    <span className="figure">
                        {comma(slot.txs)}{' '}
                        <span className="text-tx3">
                            / {comma(slot.window_txs)} window
                        </span>
                    </span>
                </Row>
                <Row label="Writable accounts">
                    <span className="figure">{comma(slot.accounts)}</span>
                </Row>
                <Row label="Carried over">
                    <span className="figure">{formatPct(slot.carried)}</span>
                </Row>
                <Row label="Giant component">
                    <span className="figure">{formatPct(slot.giant)}</span>
                </Row>
                <Row label="Vars / clauses">
                    <span className="figure">
                        {comma(slot.vars)} / {comma(slot.clauses)}
                    </span>
                </Row>
                <Row label="Solved at">
                    <span className="figure">{formatClock(slot.at)} UTC</span>
                </Row>
            </div>
        </div>
    );
};
