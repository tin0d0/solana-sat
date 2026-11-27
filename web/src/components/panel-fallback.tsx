type PanelFallbackProps = {
    name: string;
};

const reload = () => window.location.reload();

// What a panel shows when it crashed: says so plainly, keeps the grid.
export const PanelFallback = ({ name }: PanelFallbackProps) => (
    <div
        role="alert"
        className="flex min-h-[120px] flex-col justify-center gap-2 py-6"
    >
        <span className="eyebrow">{name} / Unavailable</span>
        <p className="max-w-[420px] text-[13px] text-tx2">
            This part of the page failed to draw. The rest is still live.{' '}
            <button
                type="button"
                onClick={reload}
                className="cursor-pointer text-tx underline decoration-line2 underline-offset-4 hover:decoration-tx"
            >
                Reload
            </button>
        </p>
    </div>
);
