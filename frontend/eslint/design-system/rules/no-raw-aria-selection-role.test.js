import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-raw-aria-selection-role.js';

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const ruleTester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    parserOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      ecmaFeatures: { jsx: true },
    },
  },
});

ruleTester.run('no-raw-aria-selection-role', rule, {
  valid: [
    {
      name: 'allows roles that are not selection widgets',
      code: `
        export function Probe() {
          return <div role="dialog" aria-modal="true"><span role="presentation">x</span></div>;
        }
      `,
    },
    {
      name: 'allows dynamic role expressions',
      code: `
        export function Probe({ role }: { role: string }) {
          return <div role={role} />;
        }
      `,
    },
    {
      name: 'allows non-literal template expressions',
      code: `
        const base = 'radio';
        export const Probe = () => <div role={\`\${base}\`} />;
      `,
    },
  ],
  invalid: [
    ...['radiogroup', 'listbox', 'radio', 'option'].map((role) => ({
      name: `reports role="${role}" written by hand`,
      code: `export function Probe() { return <div role="${role}">x</div>; }`,
      errors: [{ messageId: 'rawSelectionRole', data: { role } }],
    })),
    {
      name: 'reports a selection role written as a literal expression',
      code: `export const Probe = () => <button role={'radio'}>x</button>;`,
      errors: [{ messageId: 'rawSelectionRole', data: { role: 'radio' } }],
    },
    {
      name: 'reports a selection role written as a static template literal',
      code: 'export const Probe = () => <ul role={`listbox`} />;',
      errors: [{ messageId: 'rawSelectionRole', data: { role: 'listbox' } }],
    },
  ],
});
