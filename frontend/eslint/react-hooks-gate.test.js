import path from 'node:path';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const FRONTEND_ROOT = path.resolve(import.meta.dirname, '..');
const PROBE_PATH = path.resolve(FRONTEND_ROOT, 'src/__react_hooks_gate_probe__.tsx');

/** Lints a virtual TSX file with the repository's real flat config. */
async function lintProbe(code) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  const [result] = await eslint.lintText(code, { filePath: PROBE_PATH });
  return result.messages;
}

describe('react-hooks ESLint gates', () => {
  it('reports a missing dependency read by useEffect', async () => {
    const messages = await lintProbe(`
      import { useEffect, useState } from 'react';

      export function Probe({ value }: { value: string }) {
        const [state, setState] = useState(value);
        useEffect(() => {
          setState(value);
        }, []);
        return <div>{state}</div>;
      }
    `);

    expect(messages).toEqual([
      expect.objectContaining({ ruleId: 'react-hooks/exhaustive-deps', severity: 2 }),
    ]);
  });

  it('reports a hook called conditionally', async () => {
    const messages = await lintProbe(`
      import { useState } from 'react';

      export function Probe({ flag }: { flag: boolean }) {
        if (flag) {
          const [state] = useState(0);
          return <div>{state}</div>;
        }
        return null;
      }
    `);

    expect(messages).toEqual([
      expect.objectContaining({ ruleId: 'react-hooks/rules-of-hooks', severity: 2 }),
    ]);
  });

  it('accepts a component whose effect lists every reactive value', async () => {
    const messages = await lintProbe(`
      import { useEffect, useState } from 'react';

      export function Probe({ value }: { value: string }) {
        const [state, setState] = useState(value);
        useEffect(() => {
          setState(value);
        }, [value]);
        return <div>{state}</div>;
      }
    `);

    expect(messages).toEqual([]);
  });
});
