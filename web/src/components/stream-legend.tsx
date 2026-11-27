// Key to Fig 1, desktop only; phones get a one-line version under it.
export const StreamLegend = () => (
    <div className="col-span-7 flex justify-end gap-[22px] text-[12px] text-tx2 max-md:hidden">
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
            <i className="inline-block h-[14px] w-[3px] bg-tx3" />
            Cold
            <i className="ml-1 inline-block h-[10px] w-[3px] bg-sig" />
            Warm: height = time to best cut
        </span>
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
            <i className="inline-block size-[5px] rounded-full bg-tx" />
            Proved optimal
        </span>
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
            <i className="inline-block h-[14px] w-[3px] bg-tx3 opacity-25" />
            No solution in budget
        </span>
    </div>
);
