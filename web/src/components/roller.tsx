import { cn } from '@/lib/utils';

type RollerProps = {
    value: string;
    className?: string;
    // Extra room around separators (the hero's decimal point).
    separatorClassName?: string;
    // Roll time in ms. Must stay under how often the value changes, or
    // the last digit is never at rest.
    duration?: number;
};

const DIGITS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];

// An odometer: each digit is a column of 0-9 that slides to its value,
// so a changing number rolls instead of flickering. When the shape of
// the number changes (a new comma, an extra digit) the columns are
// rebuilt in place without animating.
export const Roller = ({
    value,
    className,
    separatorClassName,
    duration = 260,
}: RollerProps) => {
    const shape = value.replace(/\d/g, '0');

    return (
        <span
            className={cn('inline-flex whitespace-pre', className)}
            aria-label={value}
            role="img"
        >
            <span key={shape} className="contents" aria-hidden>
                {[...value].map((char, index) =>
                    /\d/.test(char) ? (
                        <span
                            key={index}
                            className="inline-block h-[1em] overflow-hidden align-top leading-none"
                        >
                            <span
                                className="flex flex-col transition-transform ease-out"
                                style={{
                                    transform: `translateY(${-Number(char)}em)`,
                                    transitionDuration: `${duration}ms`,
                                }}
                            >
                                {DIGITS.map((digit) => (
                                    <span
                                        key={digit}
                                        className="block h-[1em] leading-none"
                                    >
                                        {digit}
                                    </span>
                                ))}
                            </span>
                        </span>
                    ) : (
                        <span
                            key={index}
                            className={cn(
                                'inline-block h-[1em] leading-none',
                                separatorClassName,
                            )}
                        >
                            {char}
                        </span>
                    ),
                )}
            </span>
        </span>
    );
};
