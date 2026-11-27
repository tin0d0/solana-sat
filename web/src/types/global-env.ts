// Runtime config injected by the HTML shell (see index.html). Empty
// strings mean "same origin as the page".
export type GlobalEnv = {
    API_ENDPOINT: string;
    LIVE_ENDPOINT: string;
};

declare global {
    interface Window {
        GLOBAL_ENV?: Partial<GlobalEnv>;
    }
}
