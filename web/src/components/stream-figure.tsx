import { ErrorBoundary } from '@/components/error-boundary';
import { Reveal } from '@/components/reveal';
import { StreamCanvas } from '@/components/stream-canvas';
import { StreamLegend } from '@/components/stream-legend';

// Fig 1: every Solana slot, solved twice, as it happens.
export const StreamFigure = () => (
    <>
        <Reveal className="grid grid-cols-12 items-end gap-x-6 pb-3 max-md:grid-cols-1 max-md:gap-y-[10px]">
            <h1 className="col-span-5 flex items-baseline gap-3 text-[15px] font-medium tracking-[-0.01em] max-md:col-span-1">
                <span className="eyebrow">Fig 1</span>
                Every Solana slot, solved twice
            </h1>
            <StreamLegend />
        </Reveal>
        <Reveal className="relative border-y border-line">
            <ErrorBoundary name="Fig 1">
                <StreamCanvas />
            </ErrorBoundary>
        </Reveal>
        <div className="hidden pt-[10px] pb-[2px] text-[11.5px] text-tx3 max-md:block">
            <span className="text-tx2">Grey</span> cold,{' '}
            <span className="text-sig">green</span> warm. Height = time to best
            cut. Dot = proved optimal. Tap a column.
        </div>
    </>
);
