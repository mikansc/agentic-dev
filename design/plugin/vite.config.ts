import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const designRoot = resolve(here, '..');

export default defineConfig({
  server: {
    port: 4400,
    strictPort: true,
    cors: true,
    fs: { allow: [designRoot] },
  },
  preview: {
    port: 4400,
    strictPort: true,
    cors: true,
  },
  build: {
    outDir: 'dist',
    minify: false,
    lib: {
      entry: resolve(here, 'src/main.ts'),
      formats: ['iife'],
      name: 'AgenticDevPlugin',
      fileName: () => 'main.js',
    },
  },
});