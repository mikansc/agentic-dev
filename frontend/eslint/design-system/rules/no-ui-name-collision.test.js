import path from 'node:path';
import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-ui-name-collision.js';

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

const realBarrel = path.resolve(import.meta.dirname, '../../../src/components/ui/index.ts');

ruleTester.run('no-ui-name-collision', rule, {
  valid: [
    {
      name: 'allows domain-specific styled component names',
      code: `
        import styled from 'styled-components';
        const KanbanCardWrapper = styled.div\`padding: 8px;\`;
      `,
      options: [{ barrelPath: realBarrel }],
    },
    {
      name: 'allows non-styled declarations with UI names',
      code: `
        import styled from 'styled-components';
        const Button = () => null;
        const Panel = createSomething();
      `,
      options: [{ barrelPath: realBarrel }],
    },
    {
      name: 'allows UI names when styled is not imported from styled-components',
      code: `
        import styled from './local-helper';
        const Button = styled.button\`color: red;\`;
      `,
      options: [{ barrelPath: realBarrel }],
    },
  ],
  invalid: [
    {
      name: 'forbids styled.tag colliding with Button from ui barrel',
      code: `
        import styled from 'styled-components';
        const Button = styled.button\`padding: 8px;\`;
      `,
      options: [{ barrelPath: realBarrel }],
      errors: [
        {
          messageId: 'uiNameCollision',
          data: { name: 'Button' },
        },
      ],
    },
    {
      name: 'forbids styled(Comp).attrs(...) colliding with Panel from ui barrel',
      code: `
        import sc from 'styled-components';
        const Panel = sc(BasePanel).attrs({ role: 'region' })\`padding: 12px;\`;
      `,
      options: [{ barrelPath: realBarrel }],
      errors: [
        {
          messageId: 'uiNameCollision',
          data: { name: 'Panel' },
        },
      ],
    },
    {
      name: 'forbids styled(Comp).withConfig(...) colliding with Badge from ui barrel',
      code: `
        import styled from 'styled-components';
        const Badge = styled.span.withConfig({ displayName: 'Badge' })\`font-size: 12px;\`;
      `,
      options: [{ barrelPath: realBarrel }],
      errors: [
        {
          messageId: 'uiNameCollision',
          data: { name: 'Badge' },
        },
      ],
    },
  ],
});
