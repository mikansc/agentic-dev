import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const RULE_ID = 'design-system/no-aria-label-on-generic';
const FRONTEND_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');

async function lintVirtual(filePath, code) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  return eslint.lintText(code, { filePath: path.join(FRONTEND_ROOT, filePath) });
}

// Issue #451: aria-label/aria-labelledby is prohibited on the implicit `generic` role (div, span, Row, Stack,
// Panel as="div"), so the lint gate must block it outside components/ui.
describe('gate design-system/no-aria-label-on-generic', () => {
  it.each([
    '<Row as="span" aria-label="Repositórios">x</Row>',
    '<Stack aria-label="Máquinas">x</Stack>',
    '<Panel as="div" aria-label="Perguntas respondidas">x</Panel>',
    '<div aria-label="Estado">x</div>',
  ])('reports %s', async (jsx) => {
    const [result] = await lintVirtual(
      'src/components/projects/Probe.tsx',
      `import { Panel, Row, Stack } from '../ui';\nexport function Probe() { return ${jsx}; }`,
    );
    const violation = result.messages.find((message) => message.ruleId === RULE_ID);
    expect(violation, `${jsx} deveria ser bloqueado pelo lint`).toBeDefined();
    expect(violation.severity).toBe(2);
  });

  it.each([
    '<Row role="group" aria-label="Repositórios">x</Row>',
    '<Stack as="section" aria-label="Máquinas">x</Stack>',
    '<Panel aria-label="Perguntas">x</Panel>',
  ])('does not report %s', async (jsx) => {
    const [result] = await lintVirtual(
      'src/components/projects/Probe.tsx',
      `import { Panel, Row, Stack } from '../ui';\nexport function Probe() { return ${jsx}; }`,
    );
    expect(result.messages.filter((message) => message.ruleId === RULE_ID)).toEqual([]);
    expect(result.messages.filter((message) => /Definition for rule/.test(message.message))).toEqual([]);
  });

  it('does not report inside components/ui', async () => {
    const [result] = await lintVirtual(
      'src/components/ui/Probe.tsx',
      "import { Row } from './layout';\nexport function Probe() { return <Row aria-label=\"Interno\">x</Row>; }",
    );
    expect(result.messages.filter((message) => message.ruleId === RULE_ID)).toEqual([]);
    expect(result.messages.filter((message) => /Definition for rule/.test(message.message))).toEqual([]);
  });

  it('does not report inside test files', async () => {
    const [result] = await lintVirtual(
      'src/components/projects/Probe.test.tsx',
      "import { Row } from '../ui';\nexport function Probe() { return <Row aria-label=\"Teste\">x</Row>; }",
    );
    expect(result.messages.filter((message) => message.ruleId === RULE_ID)).toEqual([]);
    expect(result.messages.filter((message) => /Definition for rule/.test(message.message))).toEqual([]);
  });
});
