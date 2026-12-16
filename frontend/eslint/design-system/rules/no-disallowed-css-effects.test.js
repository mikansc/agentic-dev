import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-disallowed-css-effects.js';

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

ruleTester.run('no-disallowed-css-effects', rule, {
  valid: [
    {
      name: 'allows standard layout and token CSS properties',
      code: `
        import styled, { css } from 'styled-components';
        const Card = styled.div\`
          display: flex;
          padding: \${({ theme }) => theme.space[3]};
          border: 1px solid \${({ theme }) => theme.colors.border};
        \`;
        const helper = css\`color: inherit;\`;
      `,
    },
    {
      name: 'ignores disallowed effect names inside CSS comments',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          /* box-shadow: 0 2px 4px #000; */
          // backdrop-filter: blur(8px);
          color: red;
        \`;
      `,
    },
    {
      name: 'ignores non-styled-components template literals',
      code: `
        const query = sql\`box-shadow: 0 0 0; linear-gradient(red, blue);\`;
      `,
    },
    {
      name: 'ignores interpolated nested selectors without false effect reports',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          \${mixin}
          &:hover {
            color: red;
          }
        \`;
      `,
    },
  ],
  invalid: [
    {
      name: 'forbids box-shadow in styled.div',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: 'box-shadow' },
        },
      ],
    },
    {
      name: 'forbids backdrop-filter in nested selector inside css helper',
      code: `
        import { css } from 'styled-components';
        const glass = css\`
          @media (min-width: 768px) {
            backdrop-filter: blur(10px);
          }
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: 'backdrop-filter' },
        },
      ],
    },
    {
      name: 'forbids linear-gradient( in createGlobalStyle',
      code: `
        import { createGlobalStyle } from 'styled-components';
        const Global = createGlobalStyle\`
          body {
            background: linear-gradient(180deg, #111 0%, #222 100%);
          }
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: 'linear-gradient(' },
        },
      ],
    },
    {
      name: 'forbids -webkit-backdrop-filter in styled(Comp).attrs(...)',
      code: `
        import styled from 'styled-components';
        const Overlay = styled(Box).attrs({ role: 'dialog' })\`
          -webkit-backdrop-filter: blur(4px);
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: '-webkit-backdrop-filter' },
        },
      ],
    },
    {
      name: 'forbids box-shadow when interpolation without semicolon precedes declaration',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          \${mixin}
          box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: 'box-shadow' },
        },
      ],
    },
    {
      name: 'forbids backdrop-filter when interpolation without semicolon appears between declarations',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          color: red;
          \${mixin}
          backdrop-filter: blur(8px);
        \`;
      `,
      errors: [
        {
          messageId: 'disallowedEffect',
          data: { effect: 'backdrop-filter' },
        },
      ],
    },
  ],
});
