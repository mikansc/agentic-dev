import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-raw-css-tokens.js';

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

ruleTester.run('no-raw-css-tokens', rule, {
  valid: [
    {
      name: 'allows theme tokens, 0, auto, keywords, and relative units',
      code: `
        import styled, { createGlobalStyle } from 'styled-components';
        const Global = createGlobalStyle\`
          body {
            margin: 0;
            font-size: \${({ theme }) => theme.fontSize.base};
          }
        \`;
        const Box = styled.div\`
          padding: \${({ theme }) => theme.space(2)} \${({ theme }) => theme.space(3)};
          margin: 0 auto;
          margin-top: inherit;
          padding-bottom: unset;
          gap: 1.5em;
          row-gap: 50%;
          column-gap: 2ch;
          padding-left: 4vw;
          padding-right: 2dvw;
          margin-bottom: 5vh;
          margin-inline: 1dvh;
          font-size: 1.2em;
        \`;
      `,
    },
    {
      name: 'allows z-index theme tokens, 0, -1, auto, and keywords',
      code: `
        import styled from 'styled-components';
        const Overlay = styled.div\`
          z-index: \${({ theme }) => theme.zIndex.modal};
        \`;
        const Base = styled.div\`
          z-index: 0;
        \`;
        const Behind = styled.div\`
          z-index: -1;
        \`;
        const AutoLayer = styled.div\`
          z-index: auto;
        \`;
        const InheritLayer = styled.div\`
          z-index: inherit;
        \`;
      `,
    },
    {
      name: 'allows scroll-margin-top and non-matching properties',
      code: `
        import styled from 'styled-components';
        const Row = styled.div\`
          scroll-margin-top: 80px;
          border-width: 1px;
          width: 320px;
          max-width: 1100px;
        \`;
      `,
    },
    {
      name: 'allows down()/up() and non-dimensional @media queries',
      code: `
        import styled from 'styled-components';
        import { down, up } from '../styles/theme';
        const Panel = styled.div\`
          \${down('sm')} { padding: \${({ theme }) => theme.space(2)}; }
          \${up('lg')} { gap: \${({ theme }) => theme.space(4)}; }
          @media (prefers-reduced-motion: reduce) { animation: none; }
          @media print { display: block; }
        \`;
      `,
    },
    {
      name: 'allows ternary returning theme tokens',
      code: `
        import styled from 'styled-components';
        const Input = styled.input\`
          padding-right: \${({ $hasClear, theme }) => ($hasClear ? theme.space(8.5) : theme.space(2.5))};
          z-index: \${({ $open, theme }) => ($open ? theme.zIndex.dropdown : 0)};
        \`;
      `,
    },
  ],
  invalid: [
    {
      name: 'forbids raw px in font-size, padding, gap, and margin',
      code: `
        import styled from 'styled-components';
        const Card = styled.div\`
          font-size: 14px;
          padding: 8px;
          gap: 6px;
          margin-bottom: -1px;
        \`;
      `,
      errors: [
        { messageId: 'rawCssToken', data: { property: 'font-size', value: '14px' } },
        { messageId: 'rawCssToken', data: { property: 'padding', value: '8px' } },
        { messageId: 'rawCssToken', data: { property: 'gap', value: '6px' } },
        { messageId: 'rawCssToken', data: { property: 'margin-bottom', value: '-1px' } },
      ],
    },
    {
      name: 'forbids raw rem and mixed px + theme.space',
      code: `
        import { css } from 'styled-components';
        const mixin = css\`
          row-gap: 1.5rem;
          padding: 2px 2px \${({ theme }) => theme.space(2)};
        \`;
      `,
      errors: [
        { messageId: 'rawCssToken', data: { property: 'row-gap', value: '1.5rem' } },
        { messageId: 'rawCssToken' },
      ],
    },
    {
      name: 'forbids raw px inside interpolated ternary',
      code: `
        import styled from 'styled-components';
        const Chip = styled.span\`
          padding: \${({ $size }) => ($size === 'md' ? '3px 10px' : '2px 8px')};
        \`;
      `,
      errors: [
        { messageId: 'rawCssToken', data: { property: 'padding', value: '3px 10px' } },
      ],
    },
    {
      name: 'forbids raw integers in z-index',
      code: `
        import styled from 'styled-components';
        const Menu = styled.div\`
          z-index: 40;
        \`;
      `,
      errors: [
        { messageId: 'rawCssToken', data: { property: 'z-index', value: '40' } },
      ],
    },
    {
      name: 'forbids raw @media width queries (max-width, min-width, range syntax, interpolated)',
      code: `
        import styled from 'styled-components';
        const Grid = styled.div\`
          @media (max-width: 640px) { grid-template-columns: 1fr; }
          @media (min-width: 900px) { display: flex; }
          @media (width <= 720px) { gap: 0; }
          @media (max-width: \${NAVBAR_COMPACT_MAX}px) { display: none; }
        \`;
      `,
      errors: [
        { messageId: 'rawMediaWidth', data: { prelude: '(max-width: 640px)' } },
        { messageId: 'rawMediaWidth', data: { prelude: '(min-width: 900px)' } },
        { messageId: 'rawMediaWidth', data: { prelude: '(width <= 720px)' } },
        { messageId: 'rawMediaWidth' },
      ],
    },
  ],
});
