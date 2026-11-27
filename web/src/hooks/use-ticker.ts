import { useEffect, useState } from 'react';

// Re-renders every `every` ms and returns the local performance clock,
// for text that ages ("3 s ago") or counts down.
export const useTicker = (every: number) => {
    const [now, setNow] = useState(() => performance.now());

    useEffect(() => {
        const timer = window.setInterval(
            () => setNow(performance.now()),
            every,
        );
        return () => window.clearInterval(timer);
    }, [every]);

    return now;
};
