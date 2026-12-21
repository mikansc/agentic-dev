import path from 'node:path';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const FRONTEND_ROOT = path.resolve(import.meta.dirname, '..');
const PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__hooks_gate_probe__.tsx');

/** Lints a virtual TSX file with the repository's real flat config. */
async function lintProbe(code) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  const [result] = await eslint.lintText(code, { filePath: PROBE_PATH });
  return result.messages;
}

describe('no-identity-dep-reset ESLint gate', () => {
  it('reports a reset effect depending on an object/query reference', async () => {
    const messages = await lintProbe(`
      import { useEffect, useState } from 'react';

      export function Probe({ pipeline }: { pipeline: { data: { agent: string } } }) {
        const [selected, setSelected] = useState('');
        useEffect(() => {
          if (pipeline.data) setSelected(pipeline.data.agent);
        }, [pipeline.data]);
        return <div>{selected}</div>;
      }
    `);

    expect(messages.filter((message) => message.ruleId === 'hooks/no-identity-dep-reset')).toEqual([
      expect.objectContaining({ ruleId: 'hooks/no-identity-dep-reset', severity: 2 }),
    ]);
  });

  it('accepts a primitive stable reset key with useEffectEvent', async () => {
    const messages = await lintProbe(`
      import { useEffect, useEffectEvent, useState } from 'react';

      interface Props {
        template: { id: string; updated_at: string; name: string };
      }

      export function Probe({ template }: Props) {
        const [draft, setDraft] = useState(template.name);
        const resetKey = \`\${template.id}:\${template.updated_at}\`;
        const reset = useEffectEvent(() => setDraft(template.name));
        useEffect(() => {
          reset();
        }, [resetKey]);
        return <div>{draft}</div>;
      }
    `);

    expect(messages).toEqual([]);
  });

  it('accepts an explicitly justified identity exception', async () => {
    const messages = await lintProbe(`
      import { useEffect, useState } from 'react';

      export function Probe({ error }: { error: unknown }) {
        const [state, setState] = useState('');
        // identity-dep-reset-exception: cada rejeição é um evento novo, mesmo com payload igual.
        useEffect(() => {
          if (error) setState('error');
        }, [error]);
        return <div>{state}</div>;
      }
    `);

    expect(messages).toEqual([]);
  });
});

describe('no-router-setter-in-timer-effect ESLint gate', () => {
  it('reports a timer effect depending on useSearchParams setter', async () => {
    const messages = await lintProbe(`
      import { useEffect } from 'react';
      import { useSearchParams } from 'react-router';

      export function Probe({ qInput }: { qInput: string }) {
        const [, setParams] = useSearchParams();
        useEffect(() => {
          const timer = setTimeout(() => {
            setParams({ q: qInput }, { replace: true });
          }, 400);
          return () => clearTimeout(timer);
        }, [qInput, setParams]);
        return null;
      }
    `);

    expect(
      messages.filter((message) => message.ruleId === 'hooks/no-router-setter-in-timer-effect'),
    ).toEqual([
      expect.objectContaining({ ruleId: 'hooks/no-router-setter-in-timer-effect', severity: 2 }),
    ]);
  });

  it('accepts a timer effect reading setParams via ref', async () => {
    const messages = await lintProbe(`
      import { useEffect, useRef } from 'react';
      import { useSearchParams } from 'react-router';

      export function Probe({ qInput }: { qInput: string }) {
        const [, setParams] = useSearchParams();
        const setParamsRef = useRef(setParams);
        useEffect(() => {
          setParamsRef.current = setParams;
        }, [setParams]);
        useEffect(() => {
          const timer = setTimeout(() => {
            setParamsRef.current({ q: qInput }, { replace: true });
          }, 400);
          return () => clearTimeout(timer);
        }, [qInput]);
        return null;
      }
    `);

    expect(messages).toEqual([]);
  });

  it('accepts an explicitly justified router-setter-timer exception', async () => {
    const messages = await lintProbe(`
      import { useEffect } from 'react';
      import { useSearchParams } from 'react-router';

      export function Probe({ qInput }: { qInput: string }) {
        const [, setParams] = useSearchParams();
        // router-setter-timer-exception: reiniciar o timer a cada navegação é intencional.
        useEffect(() => {
          const timer = setTimeout(() => {
            setParams({ q: qInput }, { replace: true });
          }, 400);
          return () => clearTimeout(timer);
        }, [qInput, setParams]);
        return null;
      }
    `);

    expect(messages).toEqual([]);
  });
});
