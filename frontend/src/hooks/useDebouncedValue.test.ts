import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useDebouncedValue } from './useDebouncedValue';

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

const render = () => renderHook(({ value }) => useDebouncedValue(value, 400), { initialProps: { value: 'a' } });

describe('useDebouncedValue', () => {
  it('starts with the value it received', () => {
    expect(render().result.current).toBe('a');
  });

  it('follows the value after the delay', () => {
    const { result, rerender } = render();
    rerender({ value: 'b' });
    act(() => void vi.advanceTimersByTime(399));
    expect(result.current).toBe('a');
    act(() => void vi.advanceTimersByTime(1));
    expect(result.current).toBe('b');
  });

  it('restarts the delay on each change and keeps only the last value', () => {
    const { result, rerender } = render();
    rerender({ value: 'b' });
    act(() => void vi.advanceTimersByTime(300));
    rerender({ value: 'c' });
    act(() => void vi.advanceTimersByTime(300));
    expect(result.current).toBe('a');
    act(() => void vi.advanceTimersByTime(100));
    expect(result.current).toBe('c');
  });
});
