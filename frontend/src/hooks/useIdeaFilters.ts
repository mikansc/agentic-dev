import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import type { IdeaQuery, IdeaStatus } from '../types/api';
import { useDebouncedSearchParam } from './useDebouncedSearchParam';

/** Delay before the search is written to the URL and sent to the server. */
export const IDEA_SEARCH_DEBOUNCE_MS = 400;

/** Statuses in the order the bar shows them and the URL stores them. */
export const IDEA_STATUS_ORDER: readonly IdeaStatus[] = ['awaiting', 'refining', 'closed', 'discarded'];

/** Reads `status=a,b`: drops unknown and repeated values and sorts by `IDEA_STATUS_ORDER`. */
export function parseIdeaStatuses(raw: string | null): IdeaStatus[] {
  const wanted = new Set((raw ?? '').split(','));
  return IDEA_STATUS_ORDER.filter((status) => wanted.has(status));
}

/** Query sent to the API: trimmed `q`, and no `status` when none or all four are checked. */
export function toIdeaQuery(statuses: readonly IdeaStatus[], q: string): IdeaQuery {
  const query: IdeaQuery = {};
  if (statuses.length > 0 && statuses.length < IDEA_STATUS_ORDER.length) query.status = [...statuses];
  const trimmed = q.trim();
  if (trimmed) query.q = trimmed;
  return query;
}

/**
 * Filters of the Discover ideas list, kept in the URL (`status=a,b` and `q`) and written with `replace`,
 * preserving the other parameters. `filters.q` is the immediate text of the field; `query` is what the
 * server receives, so the search only reaches it after the typing pause.
 */
export function useIdeaFilters() {
  const [params, setParams] = useSearchParams();
  const { input, setInput, applied } = useDebouncedSearchParam('q', IDEA_SEARCH_DEBOUNCE_MS);
  const statusRaw = params.get('status');
  const statuses = useMemo(() => parseIdeaStatuses(statusRaw), [statusRaw]);

  const setStatuses = useCallback(
    (next: readonly IdeaStatus[]) => {
      const ordered = IDEA_STATUS_ORDER.filter((status) => next.includes(status));
      setParams(
        (prev) => {
          const copy = new URLSearchParams(prev);
          if (ordered.length > 0) copy.set('status', ordered.join(','));
          else copy.delete('status');
          return copy;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  /** Clears the search (field and link) and the checked situations, keeping the other parameters. */
  const clear = useCallback(() => {
    setInput('');
    setParams(
      (prev) => {
        const copy = new URLSearchParams(prev);
        copy.delete('status');
        copy.delete('q');
        return copy;
      },
      { replace: true },
    );
  }, [setParams, setInput]);

  const query = useMemo(() => toIdeaQuery(statuses, applied), [statuses, applied]);
  const filters = useMemo(() => ({ q: input, status: statuses }), [input, statuses]);

  return { filters, query, setSearch: setInput, setStatuses, clear };
}
