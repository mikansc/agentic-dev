import { describe, expect, it } from 'vitest';
import { makeModel } from '../../test/factories';
import { filterModelsByTitle } from './modelSearch';

const models = [
  makeModel({ id: 'm1', title: 'Sonnet', identifier: 'claude-sonnet-5' }),
  makeModel({ id: 'm2', title: 'Opus Principal', identifier: 'claude-opus-5-5' }),
  makeModel({ id: 'm3', title: 'Rápido', identifier: 'gemini-2.5-flash' }),
];

const titles = (list: ReturnType<typeof filterModelsByTitle>) => list.map((model) => model.title);

describe('filterModelsByTitle', () => {
  it('keeps only the models whose title contains the term', () => {
    expect(titles(filterModelsByTitle(models, 'sonn'))).toEqual(['Sonnet']);
  });

  it('ignores case', () => {
    expect(titles(filterModelsByTitle(models, 'SONNET'))).toEqual(['Sonnet']);
    expect(filterModelsByTitle(models, 'SONNET')).toEqual(filterModelsByTitle(models, 'sonnet'));
  });

  it('ignores accents', () => {
    expect(titles(filterModelsByTitle(models, 'rapido'))).toEqual(['Rápido']);
  });

  it('returns the same array when the term is empty or only spaces', () => {
    expect(filterModelsByTitle(models, '')).toBe(models);
    expect(filterModelsByTitle(models, '   ')).toBe(models);
  });

  it('trims the term', () => {
    expect(filterModelsByTitle(models, '  sonn  ')).toEqual(filterModelsByTitle(models, 'sonn'));
  });

  it('preserves the original order', () => {
    expect(titles(filterModelsByTitle(models, 'p'))).toEqual(['Opus Principal', 'Rápido']);
  });

  it('returns an empty list when nothing matches', () => {
    expect(filterModelsByTitle(models, 'xyz123')).toEqual([]);
  });

  it('does not search the identifier or the harness', () => {
    expect(filterModelsByTitle(models, 'claude-sonnet')).toEqual([]);
    expect(filterModelsByTitle(models, 'gemini-2.5')).toEqual([]);
  });
});
