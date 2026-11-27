import { defineConfig } from 'vite';
import path from 'path';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// The solver serves the live feed on /live and HTTP under /api, both on
// 127.0.0.1:8820 (docs/contract.md); `pnpm mock` serves fake data there.
// SAT_PORT=8821 (or SAT_API=<url>) points the proxy at another solver.
const api =
    process.env.SAT_API ??
    `http://127.0.0.1:${process.env.SAT_PORT ?? 8820}`;

const proxy = {
    '/api': { target: api, changeOrigin: true },
    '/live': { target: api, ws: true, changeOrigin: true },
};

export default defineConfig({
    base: '/',
    plugins: [react(), tailwindcss()],
    resolve: {
        alias: {
            '@': path.resolve(import.meta.dirname, './src'),
        },
        dedupe: ['react', 'react-dom'],
    },
    server: { proxy },
    preview: { proxy },
});
