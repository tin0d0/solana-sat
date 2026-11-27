import { Reveal } from '@/components/reveal';
import { cn } from '@/lib/utils';
import type { ReactNode } from 'react';

type MasterCellProps = {
    label: string;
    className?: string;
    labelClassName?: string;
    valueClassName?: string;
    children: ReactNode;
};

// One readout in the masthead: a label over a value, divided from its
// neighbour by a hairline.
export const MasterCell = ({
    label,
    className,
    labelClassName,
    valueClassName,
    children,
}: MasterCellProps) => (
    <Reveal
        className={cn(
            'flex h-8 min-w-0 flex-col justify-center gap-[3px] border-l border-line pl-4',
            className,
        )}
    >
        <span className={cn('eyebrow', labelClassName)}>{label}</span>
        <span
            className={cn(
                'flex items-center gap-2 whitespace-nowrap text-[12.5px] text-tx max-md:text-[12px]',
                valueClassName,
            )}
        >
            {children}
        </span>
    </Reveal>
);
