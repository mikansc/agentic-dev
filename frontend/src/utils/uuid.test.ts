import { describe, expect, it } from 'vitest';
import { isUuid } from './uuid';

describe('isUuid', () => {
  it('aceita UUID canônico em minúsculas e maiúsculas', () => {
    expect(isUuid('11111111-1111-4111-8111-111111111111')).toBe(true);
    expect(isUuid('ABCDEF12-1111-4111-8111-111111111111')).toBe(true);
  });

  it.each(['', 'abc', '11111111111141118111111111111111', '11111111-1111-4111-8111-11111111111g', ' 11111111-1111-4111-8111-111111111111'])(
    'rejeita %j',
    (value) => {
      expect(isUuid(value)).toBe(false);
    },
  );
});
