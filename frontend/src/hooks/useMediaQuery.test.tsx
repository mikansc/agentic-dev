import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useMediaQuery } from './useMediaQuery';

type Listener = () => void;

/** A `matchMedia` stand-in whose match flips on demand, as a window resize would. */
function stubMatchMedia(initial: boolean) {
  let matches = initial;
  const listeners = new Set<Listener>();
  const queries: string[] = [];
  vi.stubGlobal('matchMedia', (query: string) => {
    queries.push(query);
    return {
      get matches() {
        return matches;
      },
      addEventListener: (_type: string, listener: Listener) => listeners.add(listener),
      removeEventListener: (_type: string, listener: Listener) => listeners.delete(listener),
    };
  });
  return {
    queries,
    listeners,
    flip: (next: boolean) => {
      matches = next;
      listeners.forEach((listener) => listener());
    },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('useMediaQuery', () => {
  it('starts with the current match and follows the window as it changes', () => {
    const media = stubMatchMedia(true);

    const { result } = renderHook(() => useMediaQuery('(max-width: 900px)'));

    expect(result.current).toBe(true);
    expect(media.queries).toContain('(max-width: 900px)');
    act(() => media.flip(false));
    expect(result.current).toBe(false);
  });

  it('stops listening when it unmounts', () => {
    const media = stubMatchMedia(false);

    const { unmount } = renderHook(() => useMediaQuery('(max-width: 900px)'));
    expect(media.listeners.size).toBe(1);
    unmount();

    expect(media.listeners.size).toBe(0);
  });

  it('is false where the window cannot match media', () => {
    vi.stubGlobal('matchMedia', undefined);

    const { result } = renderHook(() => useMediaQuery('(max-width: 900px)'));

    expect(result.current).toBe(false);
  });
});
