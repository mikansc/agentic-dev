import fs from 'node:fs';
import path from 'node:path';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const FRONTEND_ROOT = path.resolve(import.meta.dirname, '..');
const PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__tautological_expect_probe__.test.tsx');
const SPEC_PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__tautological_expect_probe__.spec.ts');
const NON_TEST_PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__tautological_expect_probe__.ts');
const ESLINT_TEST_PROBE_PATH = path.resolve(
  FRONTEND_ROOT,
  'eslint/__tautological_expect_probe__.test.js',
);
const RULES_PATH = path.resolve(FRONTEND_ROOT, '../.agents/rules/frontend-tests.md');

/** Lints a virtual file with the repository's real flat config. */
async function lintProbe(code, filePath = PROBE_PATH) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  const [result] = await eslint.lintText(code, { filePath });
  return result.messages;
}

function ruleErrors(messages) {
  return messages.filter(
    (message) => message.ruleId === 'tests/no-tautological-expect' && message.severity === 2,
  );
}

describe('tautological expect guardrail (issue #426)', () => {
  it('fails lint for expect(f(x)).toBe(f(x)) in a test file', async () => {
    const messages = await lintProbe(`
      import { expect, it } from 'vitest';
      import { formatFinishedAt } from './formatFinishedAt';

      it('formats', () => {
        expect(formatFinishedAt('2026-12-01T13:45:00Z')).toBe(formatFinishedAt('2026-12-01T13:45:00Z'));
      });
    `);

    expect(messages.filter((message) => message.severity === 2)).not.toEqual([]);
  });

  it('documents independent expectations and assertions in the rendering state', () => {
    const rules = fs.readFileSync(RULES_PATH, 'utf8');

    expect(rules).toMatch(/Expectativa independente da implementação/);
    expect(rules).toMatch(/Asserção no estado que renderiza/);
  });

  it('reports tests/no-tautological-expect for expect.soft and resolves in .spec.ts files', async () => {
    const messages = await lintProbe(
      `
        import { expect, it } from 'vitest';
        it('checks', async () => {
          expect.soft(compute(1)).toEqual(compute(1));
          await expect(loadItem('a')).resolves.toBe(loadItem('a'));
        });
      `,
      SPEC_PROBE_PATH,
    );

    expect(ruleErrors(messages)).toHaveLength(2);
  });

  it('accepts different arguments, .not, and statement-scoped exception comments', async () => {
    const messages = await lintProbe(`
      import { expect, it } from 'vitest';

      it('valid cases', () => {
        expect(filterModels(models, 'SONNET')).toEqual(filterModels(models, 'sonnet'));
        expect(compute(1)).not.toBe(compute(1));
        // tautological-expect-exception: valida determinismo puro da função.
        expect(compute(1)).toBe(compute(1));
      });
    `);

    expect(ruleErrors(messages)).toEqual([]);
  });

  it('does not apply the rule outside src/**/*.{test,spec}.{ts,tsx}', async () => {
    const sample = `expect(compute(1)).toBe(compute(1));`;

    const nonTestMessages = await lintProbe(sample, NON_TEST_PROBE_PATH);
    const eslintTestMessages = await lintProbe(sample, ESLINT_TEST_PROBE_PATH);

    expect(ruleErrors(nonTestMessages)).toEqual([]);
    expect(ruleErrors(eslintTestMessages)).toEqual([]);
  });
});
