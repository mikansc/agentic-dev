import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { useLocation, useNavigate, useNavigationType } from 'react-router';
import { RouterHarness } from '../test/router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FINISHED_SEARCH_DEBOUNCE_MS, useFinishedFilters } from './useFinishedFilters';

const EPIC_ID = '11111111-1111-4111-8111-111111111111';
const USER_ID = '22222222-2222-4222-8222-222222222222';
const UNKNOWN_ID = '33333333-3333-4333-8333-333333333333';

let navigate: ReturnType<typeof useNavigate> = () => {};

function NavigationProbe({ children }: { children: ReactNode }) {
  navigate = useNavigate();
  return <>{children}</>;
}

const setup = (url = '/projects/p1/finished') => {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <RouterHarness route={url}>
      <NavigationProbe>{children}</NavigationProbe>
    </RouterHarness>
  );
  return renderHook(
    () => ({
      finished: useFinishedFilters(),
      search: useLocation().search,
      navigationType: useNavigationType(),
    }),
    { wrapper },
  );
};

const params = (search: string) => new URLSearchParams(search);

afterEach(() => {
  vi.useRealTimers();
});

describe('useFinishedFilters', () => {
  it('reads q, from, to, epic and user from the URL and maps them to the API query', () => {
    const { result } = setup(
      `/projects/p1/finished?q=login&from=2026-12-01&to=2026-12-15&epic=${EPIC_ID}&user=${USER_ID}`,
    );
    expect(result.current.finished.filters).toEqual({
      q: 'login',
      from: '2026-12-01',
      to: '2026-12-15',
      epic: EPIC_ID,
      user: USER_ID,
    });
    expect(result.current.finished.query).toEqual({
      q: 'login',
      from: '2026-12-01',
      to: '2026-12-15',
      tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
      epic_id: EPIC_ID,
      requested_by_id: USER_ID,
    });
    expect(result.current.finished.invalidRange).toBe(false);
    expect(result.current.finished.hasActiveFilters).toBe(true);
  });

  it('maps the none sentinel and sends tz only when a date is present', async () => {
    const { result } = setup(`/projects/p1/finished?from=2026-12-01&epic=none&user=none`);
    expect(result.current.finished.query).toEqual({
      from: '2026-12-01',
      tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
      epic_id: 'none',
      requested_by_id: 'none',
    });

    await act(async () => navigate('/projects/p1/finished?to=2026-12-03'));
    expect(result.current.finished.query).toEqual({
      to: '2026-12-03',
      tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });

    await act(async () => navigate('/projects/p1/finished?epic=none'));
    expect(result.current.finished.query).toEqual({ epic_id: 'none' });
  });

  it('silently discards malformed values without breaking the screen', () => {
    const { result } = setup(
      `/projects/p1/finished?from=2026-02-30&to=15-12-2026&epic=not-a-uuid&user=also-bad`,
    );
    expect(result.current.finished.filters).toEqual({ q: '', from: '', to: '', epic: null, user: null });
    expect(result.current.finished.query).toEqual({});
    expect(result.current.finished.invalidRange).toBe(false);
  });

  it('keeps an inverted range in the fields and URL but omits it from the query', () => {
    const { result } = setup('/projects/p1/finished?from=2026-12-20&to=2026-12-10&epic=none');
    expect(result.current.finished.filters).toMatchObject({ from: '2026-12-20', to: '2026-12-10' });
    expect(result.current.finished.invalidRange).toBe(true);
    expect(result.current.finished.query).toEqual({ epic_id: 'none' });
  });

  it('writes the other filters with replace and preserves unrelated params', () => {
    const { result } = setup('/projects/p1/finished?card=c1&board=DEV&epic=e1&user=u1');
    act(() => result.current.finished.update({ from: '2026-12-01', user: 'none' }));
    expect(params(result.current.search).get('card')).toBe('c1');
    expect(params(result.current.search).get('board')).toBe('DEV');
    expect(params(result.current.search).get('epic')).toBe('e1');
    expect(params(result.current.search).get('from')).toBe('2026-12-01');
    expect(params(result.current.search).get('user')).toBe('none');
    expect(result.current.navigationType).toBe('REPLACE');

    act(() => result.current.finished.update({ epic: null, from: '' }));
    const after = params(result.current.search);
    expect(after.get('epic')).toBeNull();
    expect(after.get('from')).toBeNull();
    expect(after.get('card')).toBe('c1');
    expect(after.get('board')).toBe('DEV');
  });

  it('debounces q by 400 ms before writing it to the URL and to the API query', () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/finished?card=c1&board=DEV');
    act(() => result.current.finished.update({ q: 'login' }));

    expect(result.current.finished.filters.q).toBe('login');
    expect(params(result.current.search).get('q')).toBeNull();
    expect(result.current.finished.query).toEqual({});

    act(() => vi.advanceTimersByTime(FINISHED_SEARCH_DEBOUNCE_MS - 1));
    expect(params(result.current.search).get('q')).toBeNull();
    expect(result.current.finished.query).toEqual({});

    act(() => vi.advanceTimersByTime(1));
    expect(params(result.current.search).get('q')).toBe('login');
    expect(params(result.current.search).get('card')).toBe('c1');
    expect(params(result.current.search).get('board')).toBe('DEV');
    expect(result.current.finished.query).toEqual({ q: 'login' });
    expect(result.current.navigationType).toBe('REPLACE');
  });

  it('restarts the debounce on each keystroke and keeps only the last search term', () => {
    vi.useFakeTimers();
    const { result } = setup();
    act(() => result.current.finished.update({ q: 'lo' }));
    act(() => vi.advanceTimersByTime(300));
    act(() => result.current.finished.update({ q: 'login' }));
    act(() => vi.advanceTimersByTime(300));
    expect(params(result.current.search).get('q')).toBeNull();
    act(() => vi.advanceTimersByTime(100));
    expect(params(result.current.search).get('q')).toBe('login');
  });

  it('keeps the pending q debounce when another filter changes within 400 ms', () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/finished?card=c1');
    act(() => result.current.finished.update({ q: 'login' }));
    act(() => vi.advanceTimersByTime(200));
    act(() => result.current.finished.update({ epic: EPIC_ID }));
    const afterEpic = params(result.current.search);
    expect(afterEpic.get('epic')).toBe(EPIC_ID);
    expect(afterEpic.get('q')).toBeNull();

    act(() => vi.advanceTimersByTime(200));
    expect(params(result.current.search).get('q')).toBe('login');
    expect(result.current.finished.query).toEqual({ q: 'login', epic_id: EPIC_ID });
  });

  it('follows an external URL change without writing the old search back', async () => {
    vi.useFakeTimers();
    const { result } = setup('/projects/p1/finished?q=antigo');
    act(() => result.current.finished.update({ q: 'digitando' }));
    await act(async () => navigate(`/projects/p1/finished?q=externo&epic=${UNKNOWN_ID}`));
    expect(result.current.finished.filters.q).toBe('externo');
    expect(result.current.finished.query).toEqual({ q: 'externo', epic_id: UNKNOWN_ID });

    act(() => vi.advanceTimersByTime(FINISHED_SEARCH_DEBOUNCE_MS));
    expect(params(result.current.search).get('q')).toBe('externo');
    expect(result.current.finished.query.q).toBe('externo');
  });

  it('clears all five filters immediately while keeping the Kanban card and board params', () => {
    vi.useFakeTimers();
    const { result } = setup(
      `/projects/p1/finished?q=login&from=2026-12-01&to=2026-12-10&epic=none&user=none&card=c1&board=DEV`,
    );
    act(() => result.current.finished.clear());
    const search = params(result.current.search);
    expect([...search.keys()]).toEqual(['card', 'board']);
    expect(result.current.finished.filters).toEqual({ q: '', from: '', to: '', epic: null, user: null });
    expect(result.current.finished.query).toEqual({});
    expect(result.current.finished.hasActiveFilters).toBe(false);
    expect(result.current.navigationType).toBe('REPLACE');

    act(() => vi.advanceTimersByTime(FINISHED_SEARCH_DEBOUNCE_MS));
    expect(params(result.current.search).get('q')).toBeNull();
  });

  it('ignores a blank search in the API query', () => {
    const { result } = setup('/projects/p1/finished?q=%20%20');
    expect(result.current.finished.query).toEqual({});
    expect(result.current.finished.hasActiveFilters).toBe(false);
  });
});
