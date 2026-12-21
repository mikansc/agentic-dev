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
    {
      name: 'accepts trailing exception comment on the same statement line',
      code: `expect(buildDraft(input)).toEqual(buildDraft(input)); // tautological-expect-exception: idempotente`,
    },
    {
      name: 'accepts exception comment in a contiguous comment block directly above the statement',
      code: `
        // tautological-expect-exception: valida determinismo puro.
        // comentário complementar imediatamente acima do expect.
        expect(buildDraft(input)).toEqual(buildDraft(input));
      `,
    },
    {
      name: 'accepts exception comment placed directly above expect in a concise arrow callback',
      code: `
        it('checks', () =>
          // tautological-expect-exception: valida determinismo puro.
          expect(buildDraft(input)).toEqual(buildDraft(input)),
        );
      `,
    },
    {
      name: 'accepts comparing a function called with an awaited value against the raw promise',
      code: `expect(fn(await getPromise())).toBe(fn(getPromise()));`,
    },
    {
      name: 'accepts comparing a promise against the awaited value',
      code: `expect(getPromise()).toEqual(await getPromise());`,
    },
    {
      name: 'accepts comparing an awaited value against the raw promise',
      code: `expect(await getPromise()).toBe(getPromise());`,
    },
    {
      name: 'accepts both sides awaited at root when nested await differs',
      code: `expect(await fn(await getPromise())).toBe(await fn(getPromise()));`,
    },
    {
      name: 'accepts parenthesized generic instantiations with different type arguments',
      code: `expect((fn<string>)(x)).toBe((fn<number>)(x));`,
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
      name: 'reports identical awaited call on both sides',
      code: `expect(await fn(x)).toBe(await fn(x));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call with matching nested await on both sides',
      code: `expect(fn(await getPromise())).toBe(fn(await getPromise()));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical call wrapped in TypeScript type assertions',
      code: `expect(format(value) as string).toBe(format(value)!);`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'reports identical parenthesized generic instantiations',
      code: `expect((fn<string>)(x)).toBe((fn<string>)(x));`,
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
      name: 'does not let an exception comment between two expects silence the first one',
      code: `
        expect(firstFn(1)).toBe(firstFn(1));
        // tautological-expect-exception: vale apenas para a linha abaixo.
        expect(secondFn(2)).toBe(secondFn(2));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let a trailing exception comment on the previous expect silence the next one',
      code: `
        expect(firstFn(1)).toBe(firstFn(1)); // tautological-expect-exception: reason
        expect(secondFn(2)).toBe(secondFn(2));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let a trailing exception comment on another statement silence the next expect',
      code: `
        const a = 1; // tautological-expect-exception: belongs to const a!
        expect(f(1)).toBe(f(1));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an exception comment separated by a blank line silence an expect',
      code: `
        expect(a(1)).toBe(a(1));

        // tautological-expect-exception: for b only
        expect(b(2)).toBe(b(2));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let a standalone exception comment separated by a blank line above silence an expect',
      code: `
        // tautological-expect-exception: belongs to something else

        expect(b(2)).toBe(b(2));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an inline block exception comment on the previous statement silence the next expect on the same line',
      code: `expect(firstFn(1)).toBe(firstFn(1)); /* tautological-expect-exception: for first */ expect(secondFn(2)).toBe(secondFn(2));`,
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
    {
      name: 'does not let an exception comment on it() silence a concise arrow assertion',
      code: `
        // tautological-expect-exception: comment on it()
        it('checks', () => expect(formatFinishedAt(x)).toBe(formatFinishedAt(x)));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an exception comment on describe() silence a nested concise arrow assertion',
      code: `
        // tautological-expect-exception: comment on describe()
        describe('s', () => it('c', () => expect(f(x)).toBe(f(x))));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an exception comment on it.each() silence a concise arrow assertion',
      code: `
        // tautological-expect-exception: ok
        it.each([1, 2])('case %s', (n) => expect(fn(n)).toBe(fn(n)));
      `,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
    {
      name: 'does not let an inline comment before a concise arrow callback silence the assertion inside',
      code: `it('checks', /* tautological-expect-exception: on callback */ () => expect(fn(1)).toBe(fn(1)));`,
      errors: [{ messageId: 'tautologicalExpect' }],
    },
  ],
});
