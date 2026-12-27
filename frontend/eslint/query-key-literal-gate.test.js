import path from 'node:path';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const FRONTEND_ROOT = path.resolve(import.meta.dirname, '..');
const COMPONENT_PATH = 'src/__query_key_gate_probe__.tsx';

/** Lints a virtual file with the repository's real flat config and returns the errors. */
async function lintProbe(code, relativePath = COMPONENT_PATH) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  const [result] = await eslint.lintText(code, { filePath: path.resolve(FRONTEND_ROOT, relativePath) });
  return result.messages.filter((message) => message.severity === 2);
}

const literalQuery = `
  import { useQuery } from '@tanstack/react-query';

  export function useProbe(id: string) {
    return useQuery({ queryKey: ['novaChave', id], queryFn: async () => id });
  }
`;

const gateError = expect.objectContaining({
  ruleId: 'no-restricted-syntax',
  message: expect.stringContaining('queryKeyPrefixes'),
});

describe('queryKey literal ESLint gate (issue #448)', () => {
  it('fails lint for a literal queryKey array in useQuery', async () => {
    expect(await lintProbe(literalQuery)).toEqual([gateError]);
  });

  it('fails lint for a literal queryKey array in invalidateQueries', async () => {
    const messages = await lintProbe(`
      import { useQueryClient } from '@tanstack/react-query';

      export function useProbe(projectId: string) {
        const queryClient = useQueryClient();
        return () => queryClient.invalidateQueries({ queryKey: ['board', projectId] });
      }
    `);

    expect(messages).toEqual([gateError]);
  });

  it('fails lint for a literal queryKey array in getQueriesData and removeQueries', async () => {
    const messages = await lintProbe(`
      import { useQueryClient } from '@tanstack/react-query';

      export function useProbe(cardId: string) {
        const queryClient = useQueryClient();
        return () => {
          queryClient.getQueriesData({ queryKey: ['cardByKey', cardId] });
          queryClient.removeQueries({ queryKey: ['cardRunFallbackLogs', cardId] });
        };
      }
    `);

    expect(messages).toEqual([gateError, gateError]);
  });

  it('fails lint for a literal queryKey array wrapped in `as const` or `satisfies`', async () => {
    const messages = await lintProbe(`
      import { useQuery } from '@tanstack/react-query';

      export function useProbe(id: string) {
        useQuery({ queryKey: ['asConst', id] as const, queryFn: async () => id });
        return useQuery({ queryKey: ['satisfies', id] satisfies readonly unknown[], queryFn: async () => id });
      }
    `);

    expect(messages).toEqual([gateError, gateError]);
  });

  it('fails lint for a literal queryKey array behind a double cast or a quoted property name', async () => {
    const messages = await lintProbe(`
      import { useQuery, type QueryKey } from '@tanstack/react-query';

      export function useProbe(id: string) {
        useQuery({ queryKey: ['doubleCast', id] as unknown as QueryKey, queryFn: async () => id });
        return useQuery({ 'queryKey': ['quoted', id], queryFn: async () => id });
      }
    `);

    expect(messages).toEqual([gateError, gateError]);
  });

  it('fails lint for literal queryKey arrays in ternary and nullish branches', async () => {
    const messages = await lintProbe(`
      import { useQuery } from '@tanstack/react-query';
      import { queryKeys } from './hooks/useWebSocket';

      export function useProbe(id: string, scoped: boolean, override?: readonly unknown[]) {
        useQuery({ queryKey: scoped ? ['scoped', id] : ['global'], queryFn: async () => id });
        useQuery({ queryKey: scoped ? queryKeys.idea(id) : (['fallback'] as const), queryFn: async () => id });
        return useQuery({ queryKey: override ?? ['nullish', id], queryFn: async () => id });
      }
    `);

    expect(messages).toEqual([gateError, gateError, gateError, gateError]);
  });

  it('accepts keys from the queryKeys and queryKeyPrefixes registry', async () => {
    const messages = await lintProbe(`
      import { useQuery, useQueryClient } from '@tanstack/react-query';
      import { queryKeyPrefixes, queryKeys } from './hooks/useWebSocket';

      export function useProbe(projectId: string) {
        const queryClient = useQueryClient();
        const query = useQuery({ queryKey: queryKeys.repositoryAccess(projectId), queryFn: async () => projectId });
        const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeyPrefixes.board(projectId) });
        useQuery({ queryKey: projectId ? queryKeys.project(projectId) : queryKeys.projects, queryFn: async () => projectId });
        return { query, refresh };
      }
    `);

    expect(messages).toEqual([]);
  });

  it('exempts the registry file and test files', async () => {
    expect(await lintProbe(literalQuery, 'src/hooks/useWebSocket.ts')).toEqual([]);
    expect(await lintProbe(literalQuery, 'src/components/Probe.test.tsx')).toEqual([]);
  });

  it('keeps the gate in src/test/utils.tsx next to its own re-export rule', async () => {
    const messages = await lintProbe(
      `${literalQuery}\nexport * from './factories';\n`,
      'src/test/utils.tsx',
    );

    expect(messages).toEqual([gateError, expect.objectContaining({ ruleId: 'no-restricted-syntax', message: expect.stringContaining('reexporte') })]);
  });
});
