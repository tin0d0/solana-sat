import { useMemo, useState } from 'react';
import { useWidth } from '@/hooks/use-width';
import { comma } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { Slot } from '@/types/api';
import type { PointerEvent } from 'react';

export type Series = {
    name: string;
    // Tailwind text colour for the legend and readout; the stroke.
    className: string;
    stroke: string;
    value: (slot: Slot) => number | null;
};

type SeriesChartProps = {
    slots: Slot[];
    series: Series[];
    format: (value: number) => string;
    // Fixed domain, or fitted to the data when left out.
    domain?: [number, number];
    label: string;
};

const HEIGHT = 200;
const PAD_TOP = 12;
const PAD_BOTTOM = 26;
const PAD_RIGHT = 8;

const niceTicks = (lo: number, hi: number, count = 4) => {
    const span = hi - lo || 1;
    const raw = span / count;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)!;
    const ticks: number[] = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step)
        ticks.push(Number(v.toFixed(10)));
    return ticks;
};

// A per-slot line chart over the slots on the page. A null breaks the
// line (no solution that slot). Hover or tap reads out one slot.
export const SeriesChart = ({
    slots,
    series,
    format,
    domain,
    label,
}: SeriesChartProps) => {
    const { ref, width } = useWidth<HTMLDivElement>();
    const [hover, setHover] = useState<number | null>(null);

    const frame = useMemo(() => {
        if (!slots.length || !width) return null;
        const first = slots[0].slot;
        const last = slots.at(-1)!.slot;
        let [lo, hi] = domain ?? [Infinity, -Infinity];
        if (!domain) {
            for (const slot of slots)
                for (const s of series) {
                    const v = s.value(slot);
                    if (v == null) continue;
                    lo = Math.min(lo, v);
                    hi = Math.max(hi, v);
                }
            if (!Number.isFinite(lo)) [lo, hi] = [0, 1];
            const pad = (hi - lo) * 0.1 || 1;
            lo = Math.max(0, lo - pad);
            hi += pad;
        }
        const ticks = niceTicks(lo, hi);
        const axis = Math.max(28, ...ticks.map((t) => format(t).length * 6.5 + 8));
        const plot = width - axis - PAD_RIGHT;
        const x = (slot: number) =>
            axis + ((slot - first) / Math.max(1, last - first)) * plot;
        const y = (v: number) =>
            PAD_TOP +
            (1 - (v - lo) / (hi - lo || 1)) * (HEIGHT - PAD_TOP - PAD_BOTTOM);
        const paths = series.map((s) => {
            let d = '';
            let pen = false;
            for (const slot of slots) {
                const v = s.value(slot);
                if (v == null) {
                    pen = false;
                    continue;
                }
                d += `${pen ? 'L' : 'M'}${x(slot.slot).toFixed(1)},${y(v).toFixed(1)}`;
                pen = true;
            }
            return d;
        });
        return { first, last, ticks, axis, x, y, paths };
    }, [slots, series, width, domain, format]);

    const handleMove = (event: PointerEvent<HTMLDivElement>) => {
        if (!frame || !ref.current) return;
        const rect = ref.current.getBoundingClientRect();
        const px = event.clientX - rect.left;
        let best = -1;
        let dist = Infinity;
        slots.forEach((slot, index) => {
            const d = Math.abs(frame.x(slot.slot) - px);
            if (d < dist) [best, dist] = [index, d];
        });
        setHover(best >= 0 ? best : null);
    };

    const shown = hover != null ? slots[hover] : slots.at(-1);

    return (
        <div>
            <div className="mb-3 flex flex-wrap items-baseline gap-x-5 gap-y-1 text-[12px]">
                <span className="eyebrow">
                    {shown
                        ? `${hover != null ? 'Slot' : 'Latest, slot'} ${comma(shown.slot)}`
                        : label}
                </span>
                {series.map((s) => {
                    const v = shown ? s.value(shown) : null;
                    return (
                        <span
                            key={s.name}
                            className="inline-flex items-center gap-2 whitespace-nowrap text-tx2"
                        >
                            <i
                                className="inline-block h-[2px] w-4"
                                style={{ background: s.stroke }}
                            />
                            {s.name}
                            <span className={cn('figure', s.className)}>
                                {v == null ? 'none' : format(v)}
                            </span>
                        </span>
                    );
                })}
            </div>
            <div
                ref={ref}
                className="relative touch-pan-y"
                onPointerMove={handleMove}
                onPointerDown={handleMove}
                onPointerLeave={() => setHover(null)}
            >
                <svg
                    width="100%"
                    height={HEIGHT}
                    role="img"
                    aria-label={label}
                    className="block"
                >
                    {frame && (
                        <>
                            {frame.ticks.map((tick) => (
                                <g key={tick}>
                                    <line
                                        x1={frame.axis}
                                        x2={width - PAD_RIGHT}
                                        y1={frame.y(tick)}
                                        y2={frame.y(tick)}
                                        stroke="rgba(255,255,255,0.06)"
                                    />
                                    <text
                                        x={0}
                                        y={frame.y(tick) + 3.5}
                                        fill="#65686f"
                                        fontSize={10}
                                        fontFamily="Geist Mono"
                                    >
                                        {format(tick)}
                                    </text>
                                </g>
                            ))}
                            <line
                                x1={frame.axis}
                                x2={width - PAD_RIGHT}
                                y1={HEIGHT - PAD_BOTTOM}
                                y2={HEIGHT - PAD_BOTTOM}
                                stroke="rgba(255,255,255,0.12)"
                            />
                            <text
                                x={frame.axis}
                                y={HEIGHT - 8}
                                fill="#65686f"
                                fontSize={10}
                                fontFamily="Geist Mono"
                            >
                                {comma(frame.first)}
                            </text>
                            <text
                                x={width - PAD_RIGHT}
                                y={HEIGHT - 8}
                                fill="#65686f"
                                fontSize={10}
                                fontFamily="Geist Mono"
                                textAnchor="end"
                            >
                                {comma(frame.last)}
                            </text>
                            {frame.paths.map((d, index) => (
                                <path
                                    key={series[index].name}
                                    d={d}
                                    fill="none"
                                    stroke={series[index].stroke}
                                    strokeWidth={1.25}
                                    strokeLinejoin="round"
                                />
                            ))}
                            {shown && hover != null && (
                                <line
                                    x1={frame.x(shown.slot)}
                                    x2={frame.x(shown.slot)}
                                    y1={PAD_TOP}
                                    y2={HEIGHT - PAD_BOTTOM}
                                    stroke="rgba(237,237,235,0.35)"
                                />
                            )}
                        </>
                    )}
                </svg>
            </div>
        </div>
    );
};
