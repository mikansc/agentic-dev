// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { isValidPrefix, normalizePrefix, suggestPrefix } from './boardPrefix';

// Same table as backend/tests/test_board_prefix.py.
const SUGGESTIONS: [string, string[], string][] = [
  ['agentic-dev', [], 'AD'],
  ['Speckit flow', [], 'SF'],
  ['Speckit', [], 'SP'],
  ['Kanban - Ágil Ação', [], 'KAA'],
  ['agentic-dev', ['AD'], 'ADA'],
  ['agentic-dev', ['AD', 'ADA'], 'ADG'],
  ['123 ---', [], 'KB'],
  ['a b c d e f g h i j k l', [], 'ABCDEFGHIJ'],
  ['a b c d e f g h i j k l', ['ABCDEFGHIJ'], 'ABCDEFGHIA'],
];

describe('suggestPrefix', () => {
  it.each(SUGGESTIONS)('%s with %j taken → %s', (name, taken, expected) => {
    expect(suggestPrefix(name, taken)).toBe(expected);
  });
});

describe('normalizePrefix / isValidPrefix', () => {
  it('upper-cases and keeps letters A-Z only, up to 10', () => {
    expect(normalizePrefix('sp-3c')).toBe('SPC');
    expect(normalizePrefix('abcdefghijkl')).toBe('ABCDEFGHIJ');
  });

  it('accepts 2 to 10 letters', () => {
    expect(isValidPrefix('AB')).toBe(true);
    expect(isValidPrefix('A')).toBe(false);
    expect(isValidPrefix('SP3C')).toBe(false);
  });
});
