// Number and time formatting shared by the canvas and the DOM, so every
// figure on the page prints a value the same way.

export const comma = (value: number) =>
    Math.round(value)
        .toString()
        .replace(/\B(?=(\d{3})+(?!\d))/g, ',');

export const plural = (count: number, one: string, many: string) =>
    `${comma(count)} ${count === 1 ? one : many}`;

export const formatMs = (ms: number | null | undefined) => {
    if (ms == null) return 'n/a';
    if (ms < 10) return `${ms.toFixed(2)} ms`;
    if (ms < 100) return `${ms.toFixed(1)} ms`;
    return `${Math.round(ms)} ms`;
};

export const formatPct = (share: number | null | undefined, digits = 0) => {
    if (share == null) return 'n/a';
    return `${(share * 100).toFixed(digits)}%`;
};

export const formatRatio = (ratio: number | null | undefined) => {
    if (ratio == null || !Number.isFinite(ratio)) return 'n/a';
    return `${ratio < 10 ? ratio.toFixed(1) : Math.round(ratio)}×`;
};

const pad = (value: number) => String(value).padStart(2, '0');

// UTC, 24-hour, to the second, so every time on the page matches the
// masthead.
export const formatClock = (ms: number) => {
    const date = new Date(ms);
    return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:${pad(date.getUTCSeconds())}`;
};
