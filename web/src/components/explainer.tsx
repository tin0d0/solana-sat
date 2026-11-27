import { Chapter } from '@/components/chapter';
import { comma, formatMs, formatPct } from '@/lib/format';
import { instanceUrl } from '@/lib/env';
import { useConfig } from '@/stores/live-store';
import { useLatestSlot } from '@/stores/slot-store';

const Point = ({ n, children }: { n: number; children: React.ReactNode }) => (
    <li className="grid grid-cols-[28px_minmax(0,1fr)] border-t border-line py-4 text-[14px] leading-[1.55] text-tx2">
        <span className="figure text-tx3">{n}</span>
        <span>{children}</span>
    </li>
);

// Plain English: what the two solvers are doing, and where the data is.
export const Explainer = () => {
    const config = useConfig();
    const latest = useLatestSlot();
    const threads = config?.threads ?? 4;
    const epsilon = formatPct(config?.epsilon ?? 0.1);
    const window = config?.window ?? 4;
    const budget = formatMs(config?.budget_ms ?? 300);

    return (
        <Chapter figure="About" name="What you are watching">
            <p className="mb-8 max-w-[680px] text-[clamp(20px,2vw,26px)] leading-[1.25] font-medium tracking-[-0.02em] text-balance">
                Every Solana slot poses the same puzzle. Two SAT solvers race to
                answer it; one of them keeps what it learned, and we&apos;re
                measuring whether that helps.
            </p>
            <ol className="max-w-[680px] border-b border-line">
                <Point n={1}>
                    <span className="text-tx">The puzzle.</span> Take the
                    writable accounts touched by the last {window} slots of
                    transactions and split them across {threads} threads, so
                    each thread gets a share within {epsilon} of the others.
                    A transaction whose accounts land on different threads is
                    split; the goal is as few split transactions as possible.
                </Point>
                <Point n={2}>
                    <span className="text-tx">The cold solver</span> starts from
                    nothing every slot: it encodes the puzzle, finds a balanced
                    split, then keeps asking for a smaller cut until it runs out
                    of time or proves none exists.
                </Point>
                <Point n={3}>
                    <span className="text-tx">The warm solver</span> does the
                    same, but keeps what it learned. The window slides one slot
                    at a time, so most accounts carry over (Fig 3); the
                    question is whether what it learned still helps.
                </Point>
                <Point n={4}>
                    <span className="text-tx">The race is fair.</span> Both get
                    the same {budget} budget per slot. Warm wins a slot when it
                    finds a smaller cut, or the same cut sooner. A dot in Fig 1
                    means the cut was proved optimal: asking for one fewer came
                    back unsatisfiable.
                </Point>
            </ol>
            <div className="mt-8 flex flex-wrap items-baseline gap-x-4 gap-y-2 text-[13px] text-tx2">
                <span className="eyebrow">Open data</span>
                <span>
                    Every slot&apos;s cold instance is published as weighted
                    MaxSAT (WCNF, 2022 format): the balance rules as hard
                    clauses, one weight-1 soft clause per transaction. The
                    optimum cost is the fewest split transactions.
                </span>
                {latest && (
                    <a
                        href={instanceUrl(latest.slot)}
                        download
                        className="figure text-tx underline decoration-line2 underline-offset-4 hover:decoration-tx"
                    >
                        {comma(latest.slot)}.wcnf
                    </a>
                )}
                <span className="figure text-tx3">
                    /api/instances/&lt;slot&gt;.wcnf
                </span>
            </div>
        </Chapter>
    );
};
