import fs from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { clearUiExportsCache, loadUiExports } from './ui-exports.js';

const TEMP_DIR = path.resolve(import.meta.dirname, '.tmp-ui-exports-test');

afterEach(() => {
  clearUiExportsCache();
  fs.rmSync(TEMP_DIR, { recursive: true, force: true });
});

describe('ui-exports utils', () => {
  it('loads real exports from src/components/ui/index.ts and ignores types', () => {
    const barrelPath = path.resolve(import.meta.dirname, '../../../src/components/ui/index.ts');
    const exports = loadUiExports(barrelPath);

    expect(exports.has('Button')).toBe(true);
    expect(exports.has('Panel')).toBe(true);
    expect(exports.has('Stack')).toBe(true);
    expect(exports.has('Modal')).toBe(true);
    expect(exports.has('Badge')).toBe(true);
    expect(exports.has('RouteTabs')).toBe(true);
    expect(exports.has('ButtonProps')).toBe(false);
    expect(exports.size).toBeGreaterThan(50);
  });

  it('supports export *, export { X as Y }, and excludes type-only exports', () => {
    fs.mkdirSync(TEMP_DIR, { recursive: true });
    fs.writeFileSync(
      path.join(TEMP_DIR, 'atoms.ts'),
      `
        export const PrimaryButton = () => null;
        const InternalCard = () => null;
        export { InternalCard as Card };
        export type CardProps = { title: string };
        export interface HiddenInterface { id: string }
        export { type HiddenType } from './types';
      `,
    );
    fs.writeFileSync(
      path.join(TEMP_DIR, 'types.ts'),
      `export type HiddenType = string;`,
    );
    const barrel = path.join(TEMP_DIR, 'index.ts');
    fs.writeFileSync(
      barrel,
      `
        export * from './atoms';
        export type * from './types';
        export const DirectBadge = () => null;
      `,
    );

    const first = loadUiExports(barrel);
    expect([...first].sort()).toEqual(['Card', 'DirectBadge', 'PrimaryButton']);

    // Cache hit returns the exact same Set instance when mtimeMs is unchanged.
    const second = loadUiExports(barrel);
    expect(second).toBe(first);
  });

  it('returns an empty Set when the barrel path does not exist', () => {
    const missing = loadUiExports(path.join(TEMP_DIR, 'missing.ts'));
    expect(missing.size).toBe(0);
  });
});
