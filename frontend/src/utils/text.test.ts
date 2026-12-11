// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { normalize } from './text';

describe('normalize', () => {
  it('lowercases text', () => {
    expect(normalize('REVISOR')).toBe('revisor');
  });

  it('strips accents', () => {
    expect(normalize('Revisão')).toBe('revisao');
    expect(normalize('Ação Çedilha')).toBe('acao cedilha');
  });

  it('keeps an empty string empty', () => {
    expect(normalize('')).toBe('');
  });
});
