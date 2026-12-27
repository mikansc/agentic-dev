/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // The contract tests import the shared cases of `../contracts` with `?raw`, which Vite only serves when the
    // folder is in the allow list (the default stops at this package): without it a changed JSON is denied.
    fs: { allow: ['.', '../contracts'] },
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
    projects: [
      {
        extends: true,
        test: {
          name: 'frontend',
          include: ['src/**/*.{test,spec}.{ts,tsx}'],
          environment: 'jsdom',
          // Keeps per-file isolation while creating the jsdom environment once per worker,
          // instead of once per test file (138+ environments per run).
          pool: 'vmThreads',
          globals: true,
          setupFiles: ['./src/test/setup.ts'],
          css: false,
          deps: {
            // Pre-bundles the heaviest UI dependencies once per cache, instead of letting every
            // worker resolve and transform them on each test run. styled-components,
            // react-markdown and remark-gfm are left out: their CJS build loses named exports
            // (`css`) or depends on Node's `util` once pre-bundled.
            optimizer: {
              client: {
                enabled: true,
                include: [
                  '@dnd-kit/core',
                  '@dnd-kit/sortable',
                  '@dnd-kit/utilities',
                  '@tanstack/react-query',
                  'lucide-react',
                  'react-router',
                  'recharts',
                ],
              },
            },
          },
        },
      },
      {
        test: {
          name: 'eslint',
          include: ['eslint/**/*.test.js'],
          environment: 'node',
          globals: true,
        },
      },
    ],
  },
});
