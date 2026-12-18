import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-identity-dep-reset.js';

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

ruleTester.run('no-identity-dep-reset', rule, {
  valid: [
    {
      name: 'accepts a primitive stable reset key derived from template fields',
      code: `
        import { useEffect, useEffectEvent, useState } from 'react';

        interface Props {
          template: { id: string; updated_at: string; name: string };
        }

        export function Editor({ template }: Props) {
          const [draft, setDraft] = useState(template.name);
          const resetKey = \`\${template.id}:\${template.updated_at}\`;
          const reset = useEffectEvent(() => setDraft(template.name));
          useEffect(() => {
            reset();
          }, [resetKey]);
          return <div>{draft}</div>;
        }
      `,
    },
    {
      name: 'accepts primitive state and props in the dependency array',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ id, enabled }: { id: string; enabled: boolean }) {
          const [state, setState] = useState('');
          useEffect(() => {
            setState(id);
          }, [id, enabled]);
          return <div>{state}</div>;
        }
      `,
    },
    {
      name: 'accepts a serialized primitive key for a parameters array',
      code: `
        import { useEffect, useEffectEvent, useState } from 'react';

        export function Probe({ parameters }: { parameters: { name: string }[] }) {
          const [values, setValues] = useState({});
          const resetKey = JSON.stringify(parameters);
          const reset = useEffectEvent(() => setValues({}));
          useEffect(() => {
            reset();
          }, [resetKey]);
          return <div>{JSON.stringify(values)}</div>;
        }
      `,
    },
    {
      name: 'accepts a module-level constant array (stable identity)',
      code: `
        import { useEffect, useState } from 'react';

        const EMPTY_ITEMS = [];

        export function Probe() {
          const [state, setState] = useState('');
          useEffect(() => {
            setState(EMPTY_ITEMS[0] ?? '');
          }, [EMPTY_ITEMS]);
          return <div>{state}</div>;
        }
      `,
    },
    {
      name: 'accepts an effect that only updates state inside a nested listener callback',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ items }: { items: string[] }) {
          const [state, setState] = useState('');
          useEffect(() => {
            const onEvent = () => setState(items[0] ?? '');
            window.addEventListener('focus', onEvent);
            return () => window.removeEventListener('focus', onEvent);
          }, [items]);
          return <div>{state}</div>;
        }
      `,
    },
    {
      name: 'accepts an explicit exception comment with a justification',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ error }: { error: unknown }) {
          const [state, setState] = useState('');
          // identity-dep-reset-exception: cada rejeição é um evento novo, mesmo com o mesmo payload.
          useEffect(() => {
            if (error) setState('error');
          }, [error]);
          return <div>{state}</div>;
        }
      `,
    },
    {
      name: 'ignores an effect that does not update local state',
      code: `
        import { useEffect } from 'react';

        export function Probe({ items }: { items: string[] }) {
          useEffect(() => {
            document.title = String(items.length);
          }, [items]);
          return <div>{items.length}</div>;
        }
      `,
    },
  ],
  invalid: [
    {
      name: 'reports an effect resetting state from a query data object',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ pipeline }: { pipeline: { data: { agent: string } } }) {
          const [selected, setSelected] = useState('');
          useEffect(() => {
            if (pipeline.data) setSelected(pipeline.data.agent);
          }, [pipeline.data]);
          return <div>{selected}</div>;
        }
      `,
      errors: [
        {
          messageId: 'identityDepReset',
          data: { dependency: 'pipeline.data' },
        },
      ],
    },
    {
      name: 'reports an effect resetting state from a prop array',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ parameters }: { parameters: { name: string }[] }) {
          const [values, setValues] = useState({});
          useEffect(() => {
            setValues({});
          }, [parameters]);
          return <div>{JSON.stringify(values)}</div>;
        }
      `,
      errors: [
        {
          messageId: 'identityDepReset',
          data: { dependency: 'parameters' },
        },
      ],
    },
    {
      name: 'reports an effect resetting state from an inline array expression',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ value }: { value: string }) {
          const [state, setState] = useState('');
          useEffect(() => {
            setState(value);
          }, [[value]]);
          return <div>{state}</div>;
        }
      `,
      errors: [
        {
          messageId: 'identityDepReset',
          data: { dependency: '[value]' },
        },
      ],
    },
    {
      name: 'reports an effect resetting state from a call result',
      code: `
        import { useEffect, useState } from 'react';

        export function Probe({ items }: { items: string[] }) {
          const [state, setState] = useState('');
          useEffect(() => {
            setState(state);
          }, [items.filter(Boolean)]);
          return <div>{state}</div>;
        }
      `,
      errors: [
        {
          messageId: 'identityDepReset',
          data: { dependency: 'items.filter(Boolean)' },
        },
      ],
    },
  ],
});
