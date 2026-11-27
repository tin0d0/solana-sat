import { ErrorBoundary } from '@/components/error-boundary';
import { Reveal } from '@/components/reveal';
import type { ReactNode } from 'react';

type ChapterProps = {
    figure: string;
    name: string;
    children: ReactNode;
};

// A figure below the fold: its label in the left three columns, the
// content in the right nine.
export const Chapter = ({ figure, name, children }: ChapterProps) => (
    <section className="border-b border-line">
        <div className="mx-auto grid max-w-[1440px] grid-cols-12 gap-x-6 px-8 pt-[72px] pb-20 max-md:grid-cols-1 max-md:px-4 max-md:pt-12 max-md:pb-14">
            <Reveal className="col-span-3 max-md:col-span-1 max-md:mb-[18px]">
                <span className="eyebrow block">
                    {figure} <b className="font-normal text-tx2">/ {name}</b>
                </span>
            </Reveal>
            <div className="col-span-9 col-start-4 min-w-0 max-md:col-span-1 max-md:col-start-1">
                <ErrorBoundary name={figure}>{children}</ErrorBoundary>
            </div>
        </div>
    </section>
);
