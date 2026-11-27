import type { GlobalEnv } from '@/types/global-env';

// One canonical read of the shell config so callers never reach into
// window directly.
const shell = window.GLOBAL_ENV ?? {};

const liveDefault = () => {
    const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${scheme}//${window.location.host}/live`;
};

export const env: GlobalEnv = {
    API_ENDPOINT: shell.API_ENDPOINT ?? '',
    LIVE_ENDPOINT: shell.LIVE_ENDPOINT || liveDefault(),
};

export const instanceUrl = (slot: number) =>
    `${env.API_ENDPOINT}/api/instances/${slot}.wcnf`;
