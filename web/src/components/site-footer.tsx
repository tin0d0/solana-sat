import { comma, formatMs } from '@/lib/format';
import { useConfig, useStatus } from '@/stores/live-store';

export const SiteFooter = () => {
    const status = useStatus();
    const config = useConfig();

    return (
        <div className="mx-auto max-w-[1440px] px-8 max-md:px-4">
            <div className="figure flex justify-between gap-6 border-t border-line pt-5 pb-7 text-[11.5px] text-tx3 max-md:flex-col max-md:gap-1">
                <span>Incremental SAT / Solana mainnet</span>
                {config && (
                    <span>
                        {config.threads} threads, ±{Math.round(config.epsilon * 100)}%
                        balance, {config.window}-slot window,{' '}
                        {formatMs(config.budget_ms)} budget
                        {status && `, chain at ${comma(status.rpc_slot)}`}
                    </span>
                )}
            </div>
        </div>
    );
};
