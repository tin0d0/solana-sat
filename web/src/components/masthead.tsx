import { BrandMark } from '@/components/brand-mark';
import { FeedState } from '@/components/feed-state';
import { MasterCell } from '@/components/master-cell';
import { Placeholder } from '@/components/placeholder';
import { Reveal } from '@/components/reveal';
import { SlotReadout } from '@/components/slot-readout';
import { UtcClock } from '@/components/utc-clock';
import { plural } from '@/lib/format';
import { useStatus } from '@/stores/live-store';

export const Masthead = () => {
    const status = useStatus();

    return (
        <header className="sticky top-0 z-20 border-b border-line bg-[rgba(20,21,24,0.94)] backdrop-blur-[8px] backdrop-saturate-[1.2]">
            <div className="mx-auto grid h-14 max-w-[1440px] grid-cols-12 items-center gap-x-6 px-8 max-md:h-auto max-md:grid-cols-[auto_1fr] max-md:gap-x-4 max-md:gap-y-[10px] max-md:px-4 max-md:py-[10px]">
                <Reveal className="col-span-3 flex items-center gap-[10px] text-[15px] font-semibold tracking-[-0.01em] max-md:col-span-1 max-md:col-start-1 max-md:row-start-1">
                    <BrandMark />
                    Incremental SAT
                </Reveal>
                <MasterCell
                    label="Solved slot"
                    className="col-span-2 col-start-5 max-md:col-span-1 max-md:col-start-1 max-md:row-start-2 max-md:border-l-0 max-md:pl-0"
                >
                    <SlotReadout />
                </MasterCell>
                <MasterCell
                    label="Solver"
                    className="col-span-3 max-md:col-span-1 max-md:col-start-2 max-md:row-start-2"
                >
                    <FeedState />
                </MasterCell>
                <MasterCell
                    label="Behind the chain"
                    className="col-span-2 max-md:hidden"
                >
                    {status ? (
                        <span className="figure">
                            {plural(status.lag, 'slot', 'slots')}
                        </span>
                    ) : (
                        <Placeholder />
                    )}
                </MasterCell>
                <span className="figure hidden text-right text-[11.5px] text-tx3 max-md:col-start-2 max-md:row-start-1 max-md:block">
                    {status && `${plural(status.lag, 'slot', 'slots')} behind`}
                </span>
                <MasterCell
                    label="UTC"
                    className="col-span-1 items-end border-l-0 pl-0 max-md:hidden"
                    valueClassName="figure"
                >
                    <UtcClock />
                </MasterCell>
            </div>
        </header>
    );
};
