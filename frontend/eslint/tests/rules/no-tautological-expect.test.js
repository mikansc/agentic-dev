import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-tautological-expect.js';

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

ruleTester.run('no-tautological-expect', rule, {
  valid: [
    {
      name: 'accepts an independent literal expectation',
      code: `expect(formatFinishedAt('2026-12-01T13:45:00Z')).toBe('01/12/2026');`,
    },
    {
      name: 'accepts the same function called with different arguments',
      code: `expect(filterModelsByTitle(models, 'SONNET')).toEqual(filterModelsByTitle(models, 'sonnet'));`,
    },
    {
      name: 'accepts negated assertions with .not',
      code: `expect(computeValue(x)).not.toBe(computeValue(x));`,
    },
    {
      name: 'accepts negated async assertions with .resolves.not',
      code: `await expect(fetchValue(id)).resolves.not.toEqual(fetchValue(id));`,
    },
    {
      name: 'ignores intermediate variables (out of scope per D11)',
      code: `
        const expected = formatFinishedAt('2026-12-01T13:45:00Z');
        expect(formatFinishedAt('2026-12-01T13:45:00Z')).toBe(expected);
      `,
    },
    {
      name: 'ignores comparing non-call identifiers',
      code: `expect(result).toBe(result);`,
    },
    {
      name: 'accepts explicit exception comment with tautological-expect-exception',
      code: `
        // tautological-expect-exception: valida determinismo puro da função em chamada repetida.
        expect(formatFinishedAt('2026-12-01T13:45:00Z')).toBe(formatFinishedAt('2026-12-01T13:45:00Z'));
      `,
    },
    {
      name: 'accepts explicit exception comment in Portuguese',
      code: `
        // asserção tautológica intencional: confirma idempotência estrutural.
        expect(buildDraft(input)).toEqual(buildDraft(input));
      `,
    },
  ],
  invalid: [
    {
      name: 'reports identical call in expect().toBe()',
      code: `expect(formatFinishedAt('2026-12-01T13:45:00Z')).toBe(formatFinishedAt('2026-12-01T13:45:00Z'));`,
      errors: [
        {
          messageId: 'tautologicalExpect',
          data: {
            actual: "formatFinishedAt('2026-12-01T13:45:00Z')",
            matcher: 'toBe',
          },
        },
      ],
    },
    {
      name: 'reports identical call with different quote styles',
      code: `expect(formatFinishedAt("2026-12-01T13:45:00Z")).toEqual(formatFinishedAt('2026-12-01T13:45:00Z'));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call via expect.soft()',
      code: `expect.soft(obj.compute(a, { b: 1 })).toStrictEqual(obj.compute(a, { b: 1 }));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call with await and .resolves',
      code: `await expect(loadCard(id)).resolves.toEqual(loadCard(id));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call with .rejects',
      code: `await expect(loadCard(id)).rejects.toBe(await loadCard(id));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call wrapped in TypeScript type assertions',
      code: `expect(format(value) as string).toBe(format(value)!);`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an exception comment on a previous statement silence the next statement',
      code: `
        // tautological-expect-exception: vale apenas para a linha abaixo.
        expect(pureFn(1)).toBe(pureFn(1));
        expect(otherFn(2)).toBe(otherFn(2));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an exception comment on the enclosing it() block silence assertions inside',
      code: `
        // tautological-expect-exception: comentário no bloco não deve silenciar o teste inteiro.
        it('checks', () => {
          expect(formatFinishedAt(x)).toBe(formatFinishedAt(x));
        });
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
  ],
});
