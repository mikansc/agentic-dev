import fs from 'node:fs';
import path from 'node:path';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const FRONTEND_ROOT = path.resolve(import.meta.dirname, '..');
const PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__findby_location_probe__.test.tsx');
const SPEC_PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__findby_location_probe__.spec.ts');
const NON_TEST_PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__findby_location_probe__.ts');
const ESLINT_TEST_PROBE_PATH = path.resolve(
  FRONTEND_ROOT,
  'eslint/__findby_location_probe__.test.js',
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
    (message) => message.ruleId === 'tests/no-findby-location-probe' && message.severity === 2,
  );
}

describe('LocationProbe findByTestId guardrail (issue #491)', () => {
  it('fails lint for screen.findByTestId("location") in a test file', async () => {
    const messages = await lintProbe(`
      import { screen } from '@testing-library/react';
      import { expect, it } from 'vitest';

      it('navigates', async () => {
        expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/epics/e9');
      });
    `);

    expect(ruleErrors(messages)).toHaveLength(1);
  });

  it('documents the LocationProbe waitFor guidance in frontend-tests.md', () => {
    const rules = fs.readFileSync(RULES_PATH, 'utf8');

    expect(rules).toMatch(/findBy\*.*só espera o elemento aparecer/);
    expect(rules).toMatch(/tests\/no-findby-location-probe/);
  });

  it('reports destructured findByTestId and findAllByTestId in .spec.ts files', async () => {
    const messages = await lintProbe(
      `
        import { it } from 'vitest';
        it('checks', async () => {
          await findByTestId('location');
          await screen.findAllByTestId('location');
        });
      `,
      SPEC_PROBE_PATH,
    );

    expect(ruleErrors(messages)).toHaveLength(2);
  });

  it('accepts waitFor with getByTestId("location"), findByText, and other test IDs', async () => {
    const messages = await lintProbe(`
      import { screen, waitFor } from '@testing-library/react';
      import { expect, it } from 'vitest';

      it('valid cases', async () => {
        await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1'));
        await screen.findByText('/projects/p1/epics/e9');
        await screen.findByTestId('outro-id');
      });
    `);

    expect(ruleErrors(messages)).toEqual([]);
  });

  it('does not apply the rule outside src/**/*.{test,spec}.{ts,tsx}', async () => {
    const sample = `await screen.findByTestId('location');`;

    const nonTestMessages = await lintProbe(sample, NON_TEST_PROBE_PATH);
    const eslintTestMessages = await lintProbe(sample, ESLINT_TEST_PROBE_PATH);

    expect(ruleErrors(nonTestMessages)).toEqual([]);
    expect(ruleErrors(eslintTestMessages)).toEqual([]);
  });
});
