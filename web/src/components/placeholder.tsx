// Stands in for a value that has not arrived yet: a short hairline at
// the text's height, so the layout does not jump when it lands.
export const Placeholder = () => (
    <span
        aria-label="loading"
        className="inline-block h-[0.12em] w-[1.6em] translate-y-[-0.3em] bg-line2 align-middle"
    />
);
