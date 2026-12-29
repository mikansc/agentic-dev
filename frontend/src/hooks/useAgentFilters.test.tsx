import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useLocation } from 'react-router';
import { RouterHarness } from '../test/router';
import { describe, expect, it, vi } from 'vitest';
import type { AgentTag } from '../types/api';
import { AGENT_SEARCH_DEBOUNCE_MS, parseAgentFilters, useAgentFilters } from './useAgentFilters';

const TAG_A = '11111111-1111-4111-8111-111111111111';
const TAG_B = '22222222-2222-4222-8222-222222222222';
const TAG_MISSING = '33333333-3333-4333-8333-333333333333';

const asTag = (id: string, name: string): AgentTag => ({
  id,
  name,
  color: 'teal',
  agent_count: 1,
  global_agent_count: 0,
  project_count: 1,
  created_at: '',
  updated_at: '',
});

function createWrapper(initialEntry: string) {
  let latestSearch = '';
  function LocationObserver({ children }: { children: ReactNode }) {
    const location = useLocation();
    latestSearch = location.search;
    return <>{children}</>;
  }
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <RouterHarness route={initialEntry}>
        <LocationObserver>{children}</LocationObserver>
      </RouterHarness>
    );
  }
  return { Wrapper, getSearch: () => latestSearch };
}

describe('parseAgentFilters', () => {
  it('defaults to all agents in and mode with no query params', () => {
    const parsed = parseAgentFilters(new URLSearchParams());
    expect(parsed.values).toEqual({
      q: '',
      scope: 'all',
      tagIds: [],
      tagMode: 'and',
      untagged: false,
    });
    expect(parsed.needsCleanup).toBe(false);
  });

  it('discards malformed params and marks needsCleanup', () => {
    const parsed = parseAgentFilters(
      new URLSearchParams('scope=invalid&match=xor&untagged=yes&tag=not-a-uuid&tag=' + TAG_A.toUpperCase()),
    );
    expect(parsed.values).toEqual({
      q: '',
      scope: 'all',
      tagIds: [TAG_A],
      tagMode: 'and',
      untagged: false,
    });
    expect(parsed.needsCleanup).toBe(true);
  });

  it('prioritizes untagged=1 over tag and match', () => {
    const parsed = parseAgentFilters(new URLSearchParams(`untagged=1&tag=${TAG_A}&match=or`));
    expect(parsed.values).toEqual({
      q: '',
      scope: 'all',
      tagIds: [],
      tagMode: 'and',
      untagged: true,
    });
    expect(parsed.needsCleanup).toBe(true);
  });
});

describe('useAgentFilters', () => {
  it('debounces writing q to the URL by 300ms while updating in-memory search immediately', async () => {
    vi.useFakeTimers();
    const { Wrapper, getSearch } = createWrapper('/projects/p1/settings/agents');
    const { result } = renderHook(() => useAgentFilters(), { wrapper: Wrapper });

    act(() => {
      result.current.setSearch('revisor');
    });
    expect(result.current.search).toBe('revisor');
    expect(result.current.filters.q).toBe('revisor');
    expect(getSearch()).toBe('');

    act(() => {
      vi.advanceTimersByTime(AGENT_SEARCH_DEBOUNCE_MS - 1);
    });
    expect(getSearch()).toBe('');

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(getSearch()).toBe('?q=revisor');
  });

  it('does not reset the q debounce timer when another filter changes', async () => {
    vi.useFakeTimers();
    const { Wrapper, getSearch } = createWrapper('/projects/p1/settings/agents');
    const { result } = renderHook(() => useAgentFilters(), { wrapper: Wrapper });

    act(() => {
      result.current.setSearch('rev');
    });
    act(() => {
      vi.advanceTimersByTime(150);
    });
    act(() => {
      result.current.setScope('global');
    });
    expect(getSearch()).toBe('?scope=global');

    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(new URLSearchParams(getSearch()).get('q')).toBe('rev');
    expect(new URLSearchParams(getSearch()).get('scope')).toBe('global');
  });

  it('normalizes untagged=1 with tag=<uuid> by removing tag from URL', () => {
    const { Wrapper, getSearch } = createWrapper(
      `/projects/p1/settings/agents?untagged=1&tag=${TAG_A}&match=or`,
    );
    const { result } = renderHook(() => useAgentFilters(), { wrapper: Wrapper });

    expect(result.current.filters.untagged).toBe(true);
    expect(result.current.filters.tagIds).toEqual([]);
    expect(getSearch()).toBe('?untagged=1');
  });

  it('removes unknown tag UUIDs once the catalog loads and exposes dismissible count', () => {
    const { Wrapper, getSearch } = createWrapper(
      `/projects/p1/settings/agents?tag=${TAG_A}&tag=${TAG_MISSING}`,
    );
    const catalog = [asTag(TAG_A, 'Backend'), asTag(TAG_B, 'Review')];
    const { result, rerender } = renderHook(
      ({ tags }: { tags?: AgentTag[] }) => useAgentFilters({ catalogTags: tags }),
      { wrapper: Wrapper, initialProps: { tags: undefined as AgentTag[] | undefined } },
    );

    // While catalog is undefined, URL is untouched.
    expect(result.current.removedTagsCount).toBe(0);
    expect(new URLSearchParams(getSearch()).getAll('tag')).toEqual([TAG_A, TAG_MISSING]);

    // Once catalog loads, TAG_MISSING is stripped and count is exposed.
    rerender({ tags: catalog });
    expect(result.current.removedTagsCount).toBe(1);
    expect(new URLSearchParams(getSearch()).getAll('tag')).toEqual([TAG_A]);

    act(() => {
      result.current.dismissRemovedTagsNotice();
    });
    expect(result.current.removedTagsCount).toBe(0);
  });

  it('removes match=or when all URL tags are absent from the loaded catalog', () => {
    const { Wrapper, getSearch } = createWrapper(
      `/projects/p1/settings/agents?tag=${TAG_MISSING}&match=or`,
    );
    const { result } = renderHook(
      () => useAgentFilters({ catalogTags: [asTag(TAG_A, 'Backend')] }),
      { wrapper: Wrapper },
    );

    expect(result.current.removedTagsCount).toBe(1);
    expect(getSearch()).toBe('');
  });

  it('clears the removed-tags notice when the user changes a filter', () => {
    const { Wrapper } = createWrapper(`/projects/p1/settings/agents?tag=${TAG_MISSING}`);
    const { result } = renderHook(
      () => useAgentFilters({ catalogTags: [asTag(TAG_A, 'Backend')] }),
      { wrapper: Wrapper },
    );
    expect(result.current.removedTagsCount).toBe(1);

    act(() => {
      result.current.setScope('project');
    });
    expect(result.current.removedTagsCount).toBe(0);
  });

  it('persists scope, tags, match=or and clears untagged when toggling a tag', () => {
    const { Wrapper, getSearch } = createWrapper('/projects/p1/settings/agents');
    const { result } = renderHook(() => useAgentFilters(), { wrapper: Wrapper });

    act(() => result.current.setScope('project'));
    act(() => result.current.toggleTag(TAG_A));
    act(() => result.current.toggleTag(TAG_B));
    act(() => result.current.setTagMode('or'));
    const params = new URLSearchParams(getSearch());
    expect(params.get('scope')).toBe('project');
    expect(params.getAll('tag')).toEqual([TAG_A, TAG_B]);
    expect(params.get('match')).toBe('or');

    act(() => {
      result.current.setUntagged(true);
    });
    expect(getSearch()).toBe('?scope=project&untagged=1');

    act(() => {
      result.current.toggleTag(TAG_A);
    });
    expect(getSearch()).toBe(`?scope=project&tag=${TAG_A}`);

    act(() => {
      result.current.clear();
    });
    expect(getSearch()).toBe('');
    expect(result.current.hasActiveFilters).toBe(false);
  });

  it('preserva o parâmetro agent ao alterar filtros e ao limpá-los', () => {
    const agentId = '44444444-4444-4444-8444-444444444444';
    const { Wrapper, getSearch } = createWrapper(`/projects/p1/settings/agents?agent=${agentId}&scope=project`);
    const { result } = renderHook(() => useAgentFilters(), { wrapper: Wrapper });

    act(() => result.current.toggleTag(TAG_A));
    expect(getSearch()).toBe(`?agent=${agentId}&scope=project&tag=${TAG_A}`);

    act(() => result.current.setScope('all'));
    expect(getSearch()).toBe(`?agent=${agentId}&tag=${TAG_A}`);

    act(() => result.current.clear());
    expect(getSearch()).toBe(`?agent=${agentId}`);
  });
});
