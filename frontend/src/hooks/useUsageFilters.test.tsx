import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useLocation } from 'react-router';
import { RouterHarness } from '../test/router';
import { CALLS_PAGE_SIZE, useUsageFilters } from './useUsageFilters';

const setup = (url = '/p') => {
  const wrapper = ({ children }: { children: ReactNode }) => <RouterHarness route={url}>{children}</RouterHarness>;
  return renderHook(() => ({ usage: useUsageFilters('p1'), search: useLocation().search }), { wrapper });
};

describe('useUsageFilters (call list)', () => {
  it('opens ordered by cost, descending, on the first page', () => {
    const { result } = setup();
    expect(result.current.usage.callQuery).toMatchObject({ sort: 'cost', order: 'desc', limit: CALLS_PAGE_SIZE, offset: 0 });
    expect(result.current.search).toBe('');
  });

  it('turns the stage, state and status filters into query params', () => {
    const { result } = setup('/p?stage=column:doing&state=partial,none&status=failed,cancelled&agent=a1');
    expect(result.current.usage.callQuery).toMatchObject({
      stage_kind: 'column',
      stage_key: 'doing',
      state: ['partial', 'none'],
      status: ['failed', 'cancelled'],
      agent: 'a1',
    });
  });

  it('ignores unknown values', () => {
    const { result } = setup('/p?sort=bogus&state=x&page=-3&stage=column');
    expect(result.current.usage.filters).toMatchObject({ sort: 'cost', state: [], page: 0 });
    expect(result.current.usage.callQuery.stage_kind).toBeUndefined();
  });

  it('keeps sort and page in the URL and goes back to the first page when a filter changes', () => {
    const { result } = setup();
    act(() => result.current.usage.update({ sort: 'date', order: 'asc' }));
    act(() => result.current.usage.update({ page: 2 }));
    expect(result.current.usage.callQuery).toMatchObject({ sort: 'date', order: 'asc', offset: 2 * CALLS_PAGE_SIZE });
    act(() => result.current.usage.update({ state: ['none'] }));
    expect(result.current.usage.filters.page).toBe(0);
    expect(new URLSearchParams(result.current.search).get('sort')).toBe('date');
  });
});
