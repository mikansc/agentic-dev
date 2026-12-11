/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // The backend on :8000 answers /api and /ws, keeping the session cookie on this origin (feature 012).
    proxy: {
      '/api': 'http://localhost:8000',
      '/_mock': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
      // API docs on this origin too: "Try it out" with the session cookie passes the Origin check (#154).
      '/docs': 'http://localhost:8000',
      '/redoc': 'http://localhost:8000',
      '/openapi.json': 'http://localhost:8000',
    },
  },
  test: {
    environment: 'jsdom',
    // Keeps per-file isolation while creating the jsdom environment once per worker,
    // instead of once per test file (138+ environments per run).
    pool: 'vmThreads',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
