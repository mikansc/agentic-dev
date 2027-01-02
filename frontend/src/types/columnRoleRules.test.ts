import { describe, expect, it } from 'vitest';

/**
 * No rule of the UI reads the key of the initial or final column (issue #681): they are the board columns with that
 * `role`. The keys `backlog` and `production` only name the columns a NEW board starts with, so they may appear only
 * in the files below.
 */
// Paths as `import.meta.glob` gives them: relative to this file (`src/types/`).
const ALLOWLIST: Record<string, string> = {
  './api.ts': 'DEFAULT_COLUMN_KEYS, its labels and AdvanceableColumn name the columns of a new board',
  '../components/settings/GlobalSettingsForm.tsx': 'auto-advance defaults are keyed by the columns of a new board',
};
const FIXED_KEY = /['"`](backlog|production)['"`]/;
const REMOVED_NAME = /\b(INITIAL_COLUMN_KEY|FINAL_COLUMN_KEY)\b/;

const files = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../test/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
});

function offenders(text: string): string[] {
  return text
    .split('\n')
    .flatMap((line, i) => (FIXED_KEY.test(line) || REMOVED_NAME.test(line) ? [`${i + 1}: ${line.trim()}`] : []));
}

describe('column role rules', () => {
  it('catches a rule that reads the key of the initial or final column', () => {
    expect(offenders("if (card.column === 'production') archive();")).toHaveLength(1);
    expect(offenders('const key = INITIAL_COLUMN_KEY;')).toHaveLength(1);
    expect(offenders("columns.find((c) => c.role === 'final')")).toHaveLength(0);
  });

  it('keeps every component, hook and service free of the fixed keys', () => {
    expect(Object.keys(files).length).toBeGreaterThan(100);
    const found = Object.entries(files)
      .filter(([file]) => !(file in ALLOWLIST))
      .flatMap(([file, text]) => offenders(text).map((hit) => `${file}:${hit}`));
    expect(found).toEqual([]);
  });

  it('has no stale allowlist entry', () => {
    for (const file of Object.keys(ALLOWLIST)) {
      expect(offenders(files[file] ?? '').length, file).toBeGreaterThan(0);
    }
  });
});
