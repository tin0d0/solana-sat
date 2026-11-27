import { useEffect, useRef, useState } from 'react';
import { StreamTooltip } from '@/components/stream-tooltip';
import { slotClock } from '@/lib/slot-clock';
import { StreamEngine } from '@/lib/stream-engine';
import { useIsFresh } from '@/hooks/use-fresh';
import { useConfig } from '@/stores/live-store';
import { getSlots } from '@/stores/slot-store';
import type { TooltipState } from '@/components/stream-tooltip';
import type { Slot } from '@/types/api';
import type { PointerEvent } from 'react';

const TOOLTIP_WIDTH = 248;

// Hosts the canvas and drives the engine: one animation frame loop, a
// resize observer, and pointer hit-testing for the tooltip (a tap on
// phones).
export const StreamCanvas = () => {
    const host = useRef<HTMLDivElement>(null);
    const canvas = useRef<HTMLCanvasElement>(null);
    const engine = useRef<StreamEngine | null>(null);
    const [tooltip, setTooltip] = useState<TooltipState | null>(null);
    const live = useIsFresh();
    const budget = useConfig()?.budget_ms;

    useEffect(() => {
        if (!canvas.current || !host.current) return;
        const stream = new StreamEngine(canvas.current, slotClock);
        engine.current = stream;
        let synced: Slot[] | null = null;
        let frame = 0;

        const loop = (time: number) => {
            const slots = getSlots();
            if (slots !== synced) {
                stream.sync(slots);
                synced = slots;
            }
            stream.draw(time);
            frame = requestAnimationFrame(loop);
        };

        const resize = new ResizeObserver(([entry]) => {
            if (entry) stream.layout(entry.contentRect.width);
        });
        resize.observe(host.current);
        frame = requestAnimationFrame(loop);

        return () => {
            cancelAnimationFrame(frame);
            resize.disconnect();
            engine.current = null;
        };
    }, []);

    useEffect(() => {
        if (engine.current) engine.current.live = live;
    }, [live]);

    useEffect(() => {
        if (engine.current && budget) engine.current.budgetMs = budget;
    }, [budget]);

    const hide = () => {
        if (engine.current) engine.current.hoverSlot = null;
        setTooltip((current) =>
            current ? { ...current, visible: false } : null,
        );
    };

    const handleMove = (event: PointerEvent<HTMLDivElement>) => {
        const stream = engine.current;
        if (!stream || !host.current) return;
        const rect = host.current.getBoundingClientRect();
        const x = event.clientX - rect.left;
        const found = stream.hitTest(x);
        if (!found) return hide();
        stream.hoverSlot = found.slot;
        const { width, top } = stream.metrics;
        const flip = x + 14 + TOOLTIP_WIDTH > width;
        setTooltip({
            slot: found,
            left: Math.max(0, flip ? x - 14 - TOOLTIP_WIDTH : x + 14),
            top,
            visible: true,
        });
    };

    return (
        <div
            ref={host}
            className="relative touch-pan-y"
            onPointerMove={handleMove}
            onPointerDown={handleMove}
            onPointerLeave={hide}
        >
            <canvas
                ref={canvas}
                className="block w-full"
                role="img"
                aria-label="Every solved Solana slot: time for the cold and the warm solver to reach their best cut"
            />
            <StreamTooltip state={tooltip} />
        </div>
    );
};
