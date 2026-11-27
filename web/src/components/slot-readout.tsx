import { useEffect, useRef } from 'react';
import { Placeholder } from '@/components/placeholder';
import { Roller } from '@/components/roller';
import { comma } from '@/lib/format';
import { slotClock } from '@/lib/slot-clock';
import { useSlot } from '@/stores/live-store';

// The newest solved slot, rolling, with a bar that fills over each slot.
export const SlotReadout = () => {
    const slot = useSlot();
    const fill = useRef<HTMLElement>(null);

    useEffect(() => {
        let frame = 0;
        const tick = () => {
            const t = slotClock.now();
            if (fill.current)
                fill.current.style.width = `${((t - Math.floor(t)) * 100).toFixed(1)}%`;
            frame = requestAnimationFrame(tick);
        };
        frame = requestAnimationFrame(tick);
        return () => cancelAnimationFrame(frame);
    }, []);

    return (
        <>
            {slot == null ? (
                <Placeholder />
            ) : (
                <Roller
                    value={comma(slot)}
                    className="figure text-[12.5px]"
                    duration={Math.min(260, slotClock.slotMs / 2)}
                />
            )}
            <span className="relative inline-block h-[3px] w-[44px] overflow-hidden bg-line2">
                <i ref={fill} className="absolute inset-y-0 left-0 w-0 bg-tx" />
            </span>
        </>
    );
};
