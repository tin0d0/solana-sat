import { createElement } from 'react';
import { RevealContext, useReveal } from '@/hooks/use-reveal';
import { cn } from '@/lib/utils';
import type { ElementType, ReactNode } from 'react';

type RevealProps = {
    as?: ElementType;
    className?: string;
    children?: ReactNode;
};

// A block that fades up the first time it scrolls into view, and tells
// its children (bars, counters) when that happened.
export const Reveal = ({ as = 'div', className, children }: RevealProps) => {
    const { ref, shown, delay } = useReveal<HTMLElement>();

    return (
        <RevealContext.Provider value={shown}>
            {createElement(
                as,
                {
                    ref,
                    'data-reveal': '',
                    className: cn('reveal', shown && 'is-in', className),
                    style: delay
                        ? { transitionDelay: `${delay}ms` }
                        : undefined,
                },
                children,
            )}
        </RevealContext.Provider>
    );
};
