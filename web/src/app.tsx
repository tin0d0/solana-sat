import { Explainer } from '@/components/explainer';
import { CarryFigure, CutFigure } from '@/components/figures';
import { HeadlineBand } from '@/components/headline-band';
import { Masthead } from '@/components/masthead';
import { SiteFooter } from '@/components/site-footer';
import { StreamFigure } from '@/components/stream-figure';
import { ErrorBoundary } from '@/components/error-boundary';
import { useLiveFeed } from '@/hooks/use-live-feed';
import { useSummaryPolling } from '@/hooks/use-summary-polling';

export const App = () => {
    useLiveFeed();
    useSummaryPolling();
    return (
        <>
            <Masthead />
            <main>
                <div className="mx-auto flex max-w-[1440px] flex-col px-8 pt-5 max-md:px-4">
                    <StreamFigure />
                    <ErrorBoundary name="Headline">
                        <HeadlineBand />
                    </ErrorBoundary>
                </div>
                <CutFigure />
                <CarryFigure />
                <Explainer />
                <SiteFooter />
            </main>
        </>
    );
};
