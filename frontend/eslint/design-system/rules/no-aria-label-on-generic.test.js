import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-aria-label-on-generic.js';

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

const wrap = (jsx) => `export function Probe() { return ${jsx}; }`;
const invalid = (name, jsx, attribute = 'aria-label', tag) => ({
  name,
  code: wrap(jsx),
  errors: [{ messageId: 'namedGeneric', data: { attribute, name: tag ?? jsx.match(/^<(\w+)/)[1] } }],
});

ruleTester.run('no-aria-label-on-generic', rule, {
  valid: [
    { name: 'allows an explicit semantic role', code: wrap('<Row role="group" aria-label="Repositórios">x</Row>') },
    { name: 'allows role="search" on a native div', code: wrap('<div role="search" aria-label="Filtros">x</div>') },
    { name: 'allows a semantic static as', code: wrap('<Stack as="section" aria-label="Máquinas">x</Stack>') },
    { name: 'allows a semantic as on InsetCard', code: wrap('<InsetCard as="li" aria-label="Máquina">x</InsetCard>') },
    { name: 'allows a dynamic as', code: wrap('<Row as={tag} aria-label="x">x</Row>') },
    { name: 'allows a dynamic role', code: wrap('<Row role={role} aria-label="x">x</Row>') },
    { name: 'allows a conditional role', code: wrap('<div role={ok ? "group" : undefined} aria-label="x">x</div>') },
    { name: 'allows Panel without as (renders a section)', code: wrap('<Panel aria-label="Perguntas">x</Panel>') },
    { name: 'allows Panel with a semantic as', code: wrap('<Panel as="aside" aria-label="Perguntas">x</Panel>') },
    { name: 'allows generic elements without a naming attribute', code: wrap('<Row $gap={1}>x</Row>') },
    { name: 'allows primitives that are not generic', code: wrap('<Badge aria-label="Estado">x</Badge>') },
    { name: 'allows native semantic elements', code: wrap('<nav aria-label="Principal">x</nav>') },
    { name: 'allows member-expression tags', code: wrap('<ui.Row aria-label="x">x</ui.Row>') },
    { name: 'skips elements with a spread attribute', code: wrap('<Row {...props} aria-label="x">x</Row>') },
    { name: 'allows a TS-wrapped semantic role', code: wrap('<div role={"group" as string} aria-label="x">x</div>') },
  ],
  invalid: [
    invalid('reports Row as span', '<Row as="span" aria-label="Repositórios">x</Row>'),
    invalid('reports Row without as', '<Row aria-label="Repositórios">x</Row>'),
    invalid('reports Stack', '<Stack aria-label="Máquinas">x</Stack>'),
    invalid('reports InsetCard', '<InsetCard aria-label="Máquina">x</InsetCard>'),
    invalid('reports Panel as div', '<Panel as="div" aria-label="Perguntas">x</Panel>'),
    invalid('reports Panel as span', '<Panel as="span" aria-label="Perguntas">x</Panel>'),
    invalid('reports native div', '<div aria-label="Estado">x</div>'),
    invalid('reports native span', '<span aria-label="Estado">x</span>'),
    invalid('reports aria-labelledby', '<Row aria-labelledby="title">x</Row>', 'aria-labelledby'),
    invalid('reports a template-literal aria-label', '<Stack aria-label={`Máquinas de ${repo}`}>x</Stack>'),
    invalid('reports role="presentation"', '<Row role="presentation" aria-label="x">x</Row>'),
    invalid('reports role="none"', '<Row role="none" aria-label="x">x</Row>'),
    invalid('reports role="generic"', '<Row role="generic" aria-label="x">x</Row>'),
    invalid('reports an empty role', '<Row role="" aria-label="x">x</Row>'),
    invalid('reports a role with only whitespace', '<Row role="  " aria-label="x">x</Row>'),
    invalid('reports Stack as div', '<Stack as="div" aria-label="x">x</Stack>'),
  ],
});
