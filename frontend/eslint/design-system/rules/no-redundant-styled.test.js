import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-redundant-styled.js';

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

ruleTester.run('no-redundant-styled', rule, {
  valid: [
    {
      name: 'allows composing ui/ primitives and external components with styled(Component)',
      code: `
        import styled from 'styled-components';
        import { Link } from 'react-router';
        import { Stack, Row, Text, Panel, InsetCard, PlainList } from '../components/ui';

        const Col = styled(Stack)\`min-height: 0;\`;
        const HeaderRow = styled(Row)\`justify-content: space-between;\`;
        const Label = styled(Text)\`font-weight: 600;\`;
        const Card = styled(Panel)\`min-width: 240px;\`;
        const Tile = styled(InsetCard)\`cursor: pointer;\`;
        const Items = styled(PlainList)\`max-height: 300px;\`;
        const NavLink = styled(Link)\`display: flex; align-items: center; gap: 8px;\`;
      `,
    },
    {
      name: 'ignores display: grid on div, form, and main',
      code: `
        import styled from 'styled-components';
        const Grid = styled.div\`
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 12px;
        \`;
        const Form = styled.form\`
          display: grid;
          gap: 12px;
        \`;
        const Page = styled.main\`
          display: grid;
          place-items: center;
        \`;
      `,
    },
    {
      name: 'ignores dynamic display values and non-target native tags',
      code: `
        import styled from 'styled-components';
        const Dynamic = styled.div<{ $inline?: boolean }>\`
          display: \${({ $inline }) => ($inline ? 'inline-flex' : 'block')};
          gap: 8px;
        \`;
        const Screen = styled.pre\`
          padding: 12px;
          background: #111;
          border: 1px solid #333;
          border-radius: 6px;
        \`;
        const Input = styled.input\`
          color: inherit;
          font-size: 14px;
        \`;
      `,
    },
    {
      name: 'ignores declarations inside nested selectors or media queries',
      code: `
        import styled from 'styled-components';
        const Box = styled.div\`
          position: relative;
          &:hover {
            display: flex;
            gap: 8px;
            color: red;
          }
          @media (min-width: 768px) {
            background: #fff;
            border: 1px solid #ccc;
            border-radius: 8px;
            padding: 12px;
          }
        \`;
      `,
    },
    {
      name: 'ignores interpolated nested selectors without false flex reports',
      code: `
        import styled from 'styled-components';
        const Box = styled.div\`
          \${mixin}
          &:hover {
            display: flex;
            gap: 8px;
          }
        \`;
      `,
    },
  ],
  invalid: [
    {
      name: 'forbids styled.div with display: flex + gap even with extra properties',
      code: `
        import styled from 'styled-components';
        const Columns = styled.div\`
          display: flex;
          gap: 12px;
          overflow-x: auto;
          padding-bottom: 8px;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantFlex',
          data: {
            tag: 'div',
            reason: 'flex + gap',
            primitive: 'Row',
          },
        },
      ],
    },
    {
      name: 'suggests Stack when flex-direction is column',
      code: `
        import styled from 'styled-components';
        const Wrapper = styled.div\`
          display: flex;
          flex-direction: column;
          gap: 8px;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantFlex',
          data: {
            tag: 'div',
            reason: 'flex + flex-direction',
            primitive: 'Stack',
          },
        },
      ],
    },
    {
      name: 'forbids styled.ul with display: flex + align-items and suggests PlainList',
      code: `
        import styled from 'styled-components';
        const Tools = styled.ul\`
          display: inline-flex;
          align-items: center;
          list-style: none;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantFlex',
          data: {
            tag: 'ul',
            reason: 'inline-flex + align-items',
            primitive: 'PlainList',
          },
        },
      ],
    },
    {
      name: 'forbids styled.p and styled.h2 with font-size or color',
      code: `
        import styled from 'styled-components';
        const Subtitle = styled.p\`
          font-size: 13px;
          margin: 0;
        \`;
        const Heading = styled.h2\`
          color: \${({ theme }) => theme.colors.text};
        \`;
      `,
      errors: [
        {
          messageId: 'redundantTypography',
          data: { tag: 'p', reason: 'font-size' },
        },
        {
          messageId: 'redundantTypography',
          data: { tag: 'h2', reason: 'color' },
        },
      ],
    },
    {
      name: 'forbids full panel surface on native tag even with extra properties',
      code: `
        import styled from 'styled-components';
        const CardBox = styled.article\`
          background: \${({ theme }) => theme.colors.surface};
          border: 1px solid \${({ theme }) => theme.colors.border};
          border-radius: 6px;
          padding: 12px;
          cursor: grab;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantSurface',
          data: { tag: 'article' },
        },
      ],
    },
    {
      name: 'detects flex layout when interpolation without semicolon precedes display',
      code: `
        import styled from 'styled-components';
        const Columns = styled.div\`
          \${mixin}
          display: flex;
          gap: 12px;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantFlex',
          data: {
            tag: 'div',
            reason: 'flex + gap',
            primitive: 'Row',
          },
        },
      ],
    },
    {
      name: 'detects flex layout when interpolation without semicolon appears between declarations',
      code: `
        import styled from 'styled-components';
        const Columns = styled.div\`
          display: flex;
          \${mixin}
          gap: 12px;
        \`;
      `,
      errors: [
        {
          messageId: 'redundantFlex',
          data: {
            tag: 'div',
            reason: 'flex + gap',
            primitive: 'Row',
          },
        },
      ],
    },
  ],
});
