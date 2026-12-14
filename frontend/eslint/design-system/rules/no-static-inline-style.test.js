import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-static-inline-style.js';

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

ruleTester.run('no-static-inline-style', rule, {
  valid: [
    {
      name: 'allows dynamic template literals, props, state and ternaries',
      code: `
        function Bar({ pct, visible, color }) {
          return (
            <div
              style={{
                width: \`\${pct}%\`,
                visibility: visible ? 'visible' : 'hidden',
                color,
              }}
            />
          );
        }
      `,
    },
    {
      name: 'allows CSS.Transform.toString and local dynamic style object',
      code: `
        function Sortable({ transform, transition }) {
          const style = { transform: transform ? \`translate3d(\${transform.x}px, 0, 0)\` : undefined, transition };
          return (
            <>
              <div style={{ transform: CSS.Transform.toString(transform), transition }} />
              <div style={style} />
            </>
          );
        }
      `,
    },
    {
      name: 'allows CSS custom properties (--*) even with static values',
      code: `
        function Box({ value }) {
          return <div style={{ '--x': value, '--gap': '8px' }} />;
        }
      `,
    },
    {
      name: 'allows local shadowed const even if static',
      code: `
        const shrink = { minWidth: 0 };
        function Comp() {
          const shrink = getDynamicStyle();
          return <div style={shrink} />;
        }
      `,
    },
    {
      name: 'ignores test and spec files',
      filename: 'src/components/ui/dropdown.test.tsx',
      code: `
        function TestFixture() {
          return <div style={{ position: 'relative', padding: 8 }} />;
        }
      `,
    },
    {
      name: 'ignores spec files',
      filename: 'src/components/ui/dropdown.spec.tsx',
      code: `
        function SpecFixture() {
          return <div style={{ position: 'relative' }} />;
        }
      `,
    },
  ],
  invalid: [
    {
      name: 'forbids static literal values in style={{...}}',
      code: `
        function Box() {
          return <div style={{ padding: 8, marginTop: -4, display: \`flex\` }} />;
        }
      `,
      errors: [
        { messageId: 'staticInlineStyle', data: { property: 'padding' } },
        { messageId: 'staticInlineStyle', data: { property: 'marginTop' } },
        { messageId: 'staticInlineStyle', data: { property: 'display' } },
      ],
    },
    {
      name: 'forbids static theme.* member expression values',
      code: `
        function Cell() {
          return <td style={{ background: theme.colors.bg }} />;
        }
      `,
      errors: [
        { messageId: 'staticInlineStyle', data: { property: 'background' } },
      ],
    },
    {
      name: 'forbids static properties mixed with dynamic properties',
      code: `
        function Mixed({ width }) {
          return <div style={{ width, padding: 8 }} />;
        }
      `,
      errors: [
        { messageId: 'staticInlineStyle', data: { property: 'padding' } },
      ],
    },
    {
      name: 'forbids module-scope const static style object identifier (with TS as const)',
      code: `
        const shrink = { minWidth: 0 } as const;
        function Filters() {
          return <select style={shrink} />;
        }
      `,
      errors: [
        { messageId: 'staticStyleIdentifier', data: { name: 'shrink' } },
      ],
    },
    {
      name: 'unwraps TS assertions on style value and property values',
      code: `
        function Typed() {
          return <div style={{ padding: 8 as number, color: 'red' satisfies string } as React.CSSProperties} />;
        }
      `,
      errors: [
        { messageId: 'staticInlineStyle', data: { property: 'padding' } },
        { messageId: 'staticInlineStyle', data: { property: 'color' } },
      ],
    },
  ],
});
