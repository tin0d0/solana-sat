import type { ReactNode } from 'react';

type TooltipRowProps = {
    label: string;
    children: ReactNode;
};

export const TooltipRow = ({ label, children }: TooltipRowProps) => (
    <div className="flex justify-between gap-4 py-[2px]">
        <span className="text-tx3">{label}</span>
        {children}
    </div>
);
