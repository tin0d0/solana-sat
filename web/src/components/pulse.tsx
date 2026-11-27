import { cn } from '@/lib/utils';

type PulseProps = {
    // A hollow, still dot when whatever it marks is not live.
    live?: boolean;
};

export const Pulse = ({ live = true }: PulseProps) => (
    <span
        aria-hidden
        className={cn(
            'inline-block size-1.5 shrink-0 rounded-full',
            live
                ? 'animate-[pulse-ring_1.6s_infinite] bg-tx'
                : 'border border-tx3',
        )}
    />
);
