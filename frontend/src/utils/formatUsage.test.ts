// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { formatDuration, formatTokens, formatUsd } from './formatUsage';

describe('formatUsage', () => {
  it('formats dollars in pt-BR', () => {
    expect(formatUsd(12.84)).toBe('US$ 12,84');
    expect(formatUsd(0)).toBe('US$ 0,00');
    expect(formatUsd(0.004)).toBe('< US$ 0,01');
    expect(formatUsd(null)).toBe('—');
  });

  it('formats tokens compactly', () => {
    expect(formatTokens(950)).toBe('950');
    expect(formatTokens(9800)).toBe('9,8 mil');
    expect(formatTokens(9_870_000)).toBe('9,87 mi');
  });

  it('formats durations', () => {
    expect(formatDuration(45_000)).toBe('45 s');
    expect(formatDuration(125_000)).toBe('2 min 5 s');
    expect(formatDuration(120_000)).toBe('2 min');
    expect(formatDuration(null)).toBe('—');
  });
});
