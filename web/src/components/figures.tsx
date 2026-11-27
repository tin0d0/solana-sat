import { SeriesChart } from '@/components/series-chart';
import { Chapter } from '@/components/chapter';
import { comma, formatPct } from '@/lib/format';
import { useSlots } from '@/stores/slot-store';
import type { Series } from '@/components/series-chart';

const CUT_SERIES: Series[] = [
    {
        name: 'Cold',
        className: 'text-tx',
        stroke: '#9c9ea4',
        value: (slot) => slot.cold.best,
    },
    {
        name: 'Warm',
        className: 'text-sig',
        stroke: '#3ddc84',
        value: (slot) => slot.warm.best,
    },
];

const CARRY_SERIES: Series[] = [
    {
        name: 'Carried over',
        className: 'text-sig',
        stroke: '#3ddc84',
        value: (slot) => slot.carried,
    },
    {
        name: 'Giant component',
        className: 'text-tx',
        stroke: '#9c9ea4',
        value: (slot) => slot.giant,
    },
];

const SHARE: [number, number] = [0, 1];
const pct = (v: number) => formatPct(v);
const count = (v: number) => comma(v);

const Lede = ({ children }: { children: React.ReactNode }) => (
    <p className="mb-8 max-w-[620px] text-[15px] leading-[1.5] text-tx2 text-pretty">
        {children}
    </p>
);

export const CutFigure = () => {
    const slots = useSlots();
    return (
        <Chapter figure="Fig 2" name="Cut quality">
            <Lede>
                <span className="text-tx">
                    Transactions split across threads, per slot.
                </span>{' '}
                Lower is better. Both solvers get the same budget; a break in a
                line is a slot where that solver found no balanced split in
                time.
            </Lede>
            <SeriesChart
                slots={slots}
                series={CUT_SERIES}
                format={count}
                label="Best cut per slot"
            />
        </Chapter>
    );
};

export const CarryFigure = () => {
    const slots = useSlots();
    return (
        <Chapter figure="Fig 3" name="How much carries over">
            <Lede>
                <span className="text-tx">
                    What the warm solver can reuse.
                </span>{' '}
                Carried over is the share of this window&apos;s accounts that
                were already in the previous window. Giant component is the
                share of transactions tied together in one conflict cluster;
                the bigger it is, the harder the split.
            </Lede>
            <SeriesChart
                slots={slots}
                series={CARRY_SERIES}
                format={pct}
                domain={SHARE}
                label="Carried and giant per slot"
            />
        </Chapter>
    );
};
