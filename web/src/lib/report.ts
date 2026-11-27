// The single capture point for render errors (see the error boundaries).
// The dashboard has no error tracker yet; when one is added (Sentry,
// DSN in GLOBAL_ENV), it hooks in here and nowhere else.
export const report = (error: Error, context: Record<string, string>) => {
    console.error('[incremental-sat]', error, context);
};
