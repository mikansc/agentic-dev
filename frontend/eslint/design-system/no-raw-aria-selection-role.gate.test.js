import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const RULE_ID = 'design-system/no-raw-aria-selection-role';
const FRONTEND_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');

async function lintVirtual(filePath, code) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  return eslint.lintText(code, { filePath: path.join(FRONTEND_ROOT, filePath) });
}

describe('gate design-system/no-raw-aria-selection-role', () => {
  it.each(['radiogroup', 'listbox', 'radio', 'option'])(
    'reports role="%s" written by hand outside components/ui',
    async (role) => {
      const [result] = await lintVirtual(
        'src/components/templates/Probe.tsx',
        `export function Probe() { return <div role="${role}">x</div>; }`,
      );
      const violation = result.messages.find((message) => message.ruleId === RULE_ID);
      expect(violation, `role="${role}" fora de components/ui deveria ser bloqueado pelo lint`).toBeDefined();
      expect(violation.severity).toBe(2);
    },
  );

  it('does not report selection roles inside components/ui', async () => {
    const [result] = await lintVirtual(
      'src/components/ui/probe.tsx',
      'export function Probe() { return <div role="radiogroup"><button role="radio">x</button></div>; }',
    );
    expect(result.messages.filter((message) => message.ruleId === RULE_ID)).toEqual([]);
  });

  it('does not report selection roles in test files', async () => {
    const [result] = await lintVirtual(
      'src/components/templates/Probe.test.tsx',
      'export const probe = <div role="listbox"><div role="option">x</div></div>;',
    );
    expect(result.messages.filter((message) => message.ruleId === RULE_ID)).toEqual([]);
  });

  it('current consumers outside components/ui have no raw selection roles', async () => {
    const consumers = [
      'src/components/templates/OwnerSelector.tsx',
      'src/components/templates/TemplateCatalog.tsx',
      'src/components/projects/RepoPicker.tsx',
      'src/components/epic/DecisionRow.tsx',
      'src/components/layout/CommandPalette.tsx',
    ];
    const findings = [];
    for (const file of consumers) {
      const code = await readFile(path.join(FRONTEND_ROOT, file), 'utf8');
      code.split('\n').forEach((line, index) => {
        const match = line.match(/role=["'](radiogroup|listbox|radio|option)["']/);
        if (match) findings.push(`${file}:${index + 1} role="${match[1]}"`);
      });
    }
    expect(findings).toEqual([]);
  });
});
