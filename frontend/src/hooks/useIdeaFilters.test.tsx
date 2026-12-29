import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useLocation } from 'react-router';
import { RouterHarness } from '../test/router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { IDEA_SEARCH_DEBOUNCE_MS, useIdeaFilters } from './useIdeaFilters';

const setup = (url = '/projects/p1/discover') => {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <RouterHarness route={url}>{children}</RouterHarness>
  );
  return renderHook(() => ({ ideas: useIdeaFilters(), search: useLocation().search }), { wrapper });
};

afterEach(() => {
  vi.useRealTimers();
});

describe('useIdeaFilters', () => {
  it('starts without filters and an empty query', () => {
    const { result } = setup();
    expect(result.current.ideas.filters).toEqual({ q: '', status: [] });
    expect(result.current.ideas.query).toEqual({});
  });

  it('reads status and q from the link, sorting the statuses', () => {
    const { result } = setup('/projects/p1/discover?status=closed,awaiting&q=%20pdf%20');
    expect(result.current.ideas.filters.status).toEqual(['awaiting', 'closed']);
    expect(result.current.ideas.query).toEqual({ status: ['awaiting', 'closed'], q: 'pdf' });
  });

  it('applies only the valid part of an invalid link', () => {
    const { result } = setup('/projects/p1/discover?status=bogus,refining,refining,,');
    expect(result.current.ideas.filters.status).toEqual(['refining']);
    expect(result.current.ideas.query).toEqual({ status: ['refining'] });
  });

  it('queries without status when all four statuses are checked, keeping them in the link', () => {
    const { result } = setup('/projects/p1/discover?status=discarded,closed,refining,awaiting');
    expect(result.current.ideas.query).toEqual({});
    expect(result.current.ideas.filters.status).toHaveLength(4);
    act(() => result.current.ideas.setStatuses(['awaiting']));
    expect(result.current.ideas.query).toEqual({ status: ['awaiting'] });
  });

  it('writes the statuses ordered, with replace, preserving other parameters', () => {
    const { result } = setup('/projects/p1/discover?foo=bar');
    act(() => result.current.ideas.setStatuses(['closed', 'awaiting']));
    expect(new URLSearchParams(result.current.search).get('status')).toBe('awaiting,closed');
    expect(new URLSearchParams(result.current.search).get('foo')).toBe('bar');
    act(() => result.current.ideas.setStatuses([]));
    expect(new URLSearchParams(result.current.search).has('status')).toBe(false);
    expect(new URLSearchParams(result.current.search).get('foo')).toBe('bar');
  });

  it('turns fast typing into one query after the pause', () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/discover?foo=bar');
    for (const text of ['e', 'ex', 'exp']) {
      act(() => result.current.ideas.setSearch(text));
      act(() => void vi.advanceTimersByTime(IDEA_SEARCH_DEBOUNCE_MS - 100));
    }
    expect(result.current.ideas.filters.q).toBe('exp');
    expect(result.current.ideas.query).toEqual({});
    act(() => void vi.advanceTimersByTime(100));
    expect(result.current.ideas.query).toEqual({ q: 'exp' });
    expect(new URLSearchParams(result.current.search).get('q')).toBe('exp');
    expect(new URLSearchParams(result.current.search).get('foo')).toBe('bar');
  });

  it('removes q from the link when the field is cleared', () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/discover?q=pdf');
    act(() => result.current.ideas.setSearch(''));
    act(() => void vi.advanceTimersByTime(IDEA_SEARCH_DEBOUNCE_MS));
    expect(result.current.search).toBe('');
    expect(result.current.ideas.query).toEqual({});
  });

  it('clears search and situations at once, keeping the other parameters', () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/discover?foo=bar&status=closed&q=pdf');
    act(() => result.current.ideas.clear());
    act(() => void vi.advanceTimersByTime(IDEA_SEARCH_DEBOUNCE_MS));
    expect(result.current.search).toBe('?foo=bar');
    expect(result.current.ideas.filters).toEqual({ q: '', status: [] });
    expect(result.current.ideas.query).toEqual({});
  });
});
