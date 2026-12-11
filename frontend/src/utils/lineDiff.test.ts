// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { lineDiff } from './lineDiff';

describe('lineDiff', () => {
  it('keeps common lines and marks removals and additions', () => {
    expect(lineDiff('a\nb\nc', 'a\nx\nc\nd')).toEqual([
      { type: 'same', text: 'a' },
      { type: 'del', text: 'b' },
      { type: 'add', text: 'x' },
      { type: 'same', text: 'c' },
      { type: 'add', text: 'd' },
    ]);
  });

  it('handles identical and empty texts', () => {
    expect(lineDiff('a\nb', 'a\nb')).toEqual([
      { type: 'same', text: 'a' },
      { type: 'same', text: 'b' },
    ]);
    expect(lineDiff('', 'a')).toEqual([{ type: 'add', text: 'a' }]);
    expect(lineDiff('a', '')).toEqual([{ type: 'del', text: 'a' }]);
    expect(lineDiff('', '')).toEqual([]);
  });

  it('finds the longest common subsequence', () => {
    const diff = lineDiff('x\na\nb\nc', 'a\nb\nc\ny');
    expect(diff.filter((l) => l.type === 'same').map((l) => l.text)).toEqual(['a', 'b', 'c']);
    expect(diff.filter((l) => l.type !== 'same')).toEqual([
      { type: 'del', text: 'x' },
      { type: 'add', text: 'y' },
    ]);
  });
});
