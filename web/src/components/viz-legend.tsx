import { cn } from '@/lib/utils';
import type { ReactNode } from 'react';

type VizLegendProps = {
    className?: string;
    children: ReactNode;
};

export const VizLegend = ({ className, children }: VizLegendProps) => (
    <div className={cn('mt-3 flex gap-4 text-[11.5px] text-tx3', className)}>
        {children}
    </div>
);
