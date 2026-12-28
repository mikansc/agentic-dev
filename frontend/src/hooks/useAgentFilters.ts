import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import type { AgentScopeFilter, AgentTagMode } from '../components/agents/agentSearch';
import type { AgentTag } from '../types/api';
import { useDebouncedSearchParam } from './useDebouncedSearchParam';

/** Atraso antes de gravar o termo de busca `q` na URL. */
export const AGENT_SEARCH_DEBOUNCE_MS = 300;

export interface AgentFilterValues {
  q: string;
  scope: AgentScopeFilter;
  tagIds: string[];
  tagMode: AgentTagMode;
  untagged: boolean;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const FILTER_KEYS = ['q', 'scope', 'tag', 'match', 'untagged'] as const;

export interface ParsedAgentFilters {
  values: AgentFilterValues;
  /** True when the raw URL had malformed values or `untagged=1` combined with `tag`. */
  needsCleanup: boolean;
}

/**
 * Normaliza os parâmetros de filtro da URL de `/projects/:projectId/settings/agents`.
 * - Valores malformados são descartados.
 * - `tag` aceita múltiplos UUIDs (deduplicados em minúsculas).
 * - `untagged=1` combinado com `tag=<uuid>` prioriza `untagged` e limpa `tag`/`match`.
 */
export function parseAgentFilters(params: URLSearchParams): ParsedAgentFilters {
  let needsCleanup = false;

  const rawScope = params.get('scope');
  let scope: AgentScopeFilter = 'all';
  if (rawScope === 'project' || rawScope === 'global') {
    scope = rawScope;
  } else if (rawScope !== null) {
    needsCleanup = true;
  }

  const rawUntagged = params.get('untagged');
  let untagged = false;
  if (rawUntagged === '1') {
    untagged = true;
  } else if (rawUntagged !== null) {
    needsCleanup = true;
  }

  const rawTags = params.getAll('tag');
  const seen = new Set<string>();
  const parsedTagIds: string[] = [];
  for (const raw of rawTags) {
    if (UUID.test(raw)) {
      const normalized = raw.toLowerCase();
      if (seen.has(normalized)) {
        needsCleanup = true;
      } else {
        seen.add(normalized);
        parsedTagIds.push(normalized);
      }
      if (raw !== normalized) needsCleanup = true;
    } else {
      needsCleanup = true;
    }
  }

  const rawMatch = params.get('match');
  let tagMode: AgentTagMode = 'and';
  if (rawMatch === 'or') {
    tagMode = 'or';
  } else if (rawMatch !== null) {
    needsCleanup = true;
  }

  let tagIds = parsedTagIds;
  if (untagged && parsedTagIds.length > 0) {
    tagIds = [];
    needsCleanup = true;
  }
  if (untagged && rawMatch !== null) {
    needsCleanup = true;
  }

  return {
    values: {
      q: params.get('q') ?? '',
      scope,
      tagIds,
      tagMode: untagged ? 'and' : tagMode,
      untagged,
    },
    needsCleanup,
  };
}

function writeFilterParams(next: URLSearchParams, values: Omit<AgentFilterValues, 'q'>): void {
  if (values.scope === 'project' || values.scope === 'global') next.set('scope', values.scope);
  else next.delete('scope');

  next.delete('tag');
  if (values.untagged) {
    next.set('untagged', '1');
    next.delete('match');
  } else {
    next.delete('untagged');
    for (const id of values.tagIds) next.append('tag', id);
    if (values.tagMode === 'or') next.set('match', 'or');
    else next.delete('match');
  }
}

export function hasActiveAgentFilters(filters: AgentFilterValues): boolean {
  return (
    filters.q.trim() !== '' ||
    filters.scope !== 'all' ||
    filters.tagIds.length > 0 ||
    filters.untagged
  );
}

export interface UseAgentFiltersOptions {
  /** Catálogo carregado de `queryKeys.agentTags`. `undefined` enquanto carrega ou em erro. */
  catalogTags?: readonly AgentTag[];
}

/**
 * Persistência e normalização dos filtros de agentes na URL (D6).
 * - `q` tem filtragem imediata em memória e é gravado na URL com debounce de 300 ms.
 * - `scope`, `tag` (repetido), `match` e `untagged` são gravados imediatamente com `replace: true`.
 * - UUIDs ausentes do catálogo carregado são removidos da URL com aviso dispensável (`removedTagsCount`).
 */
export function useAgentFilters({ catalogTags }: UseAgentFiltersOptions = {}) {
  const [params, setParams] = useSearchParams();
  const parsed = useMemo(() => parseAgentFilters(params), [params]);
  const urlFilters = parsed.values;
  const { input: qInput, setInput: setQInput } = useDebouncedSearchParam('q', AGENT_SEARCH_DEBOUNCE_MS);
  const [removedTagsCount, setRemovedTagsCount] = useState(0);

  const setParamsRef = useRef(setParams);
  useEffect(() => {
    setParamsRef.current = setParams;
  }, [setParams]);

  // Remove parâmetros malformados, `tag` quando `untagged=1` e normaliza duplicatas/caixa.
  const urlKey = useMemo(
    () =>
      JSON.stringify({
        s: urlFilters.scope,
        t: urlFilters.tagIds,
        m: urlFilters.tagMode,
        u: urlFilters.untagged,
        c: parsed.needsCleanup,
      }),
    [urlFilters.scope, urlFilters.tagIds, urlFilters.tagMode, urlFilters.untagged, parsed.needsCleanup],
  );

  useEffect(() => {
    if (!parsed.needsCleanup) return;
    setParamsRef.current(
      (prev) => {
        const current = parseAgentFilters(prev);
        if (!current.needsCleanup) return prev;
        const next = new URLSearchParams(prev);
        writeFilterParams(next, current.values);
        return next;
      },
      { replace: true },
    );
  }, [parsed.needsCleanup, urlKey]);

  // Quando o catálogo de tags estiver carregado, descarta UUIDs inexistentes/excluídos.
  const catalogIdsKey = useMemo(
    () => (catalogTags === undefined ? null : catalogTags.map((tag) => tag.id.toLowerCase()).sort().join(',')),
    [catalogTags],
  );
  const urlTagIdsKey = urlFilters.tagIds.join(',');

  useEffect(() => {
    if (catalogIdsKey === null || urlTagIdsKey === '') return;
    const validIds = new Set(catalogIdsKey ? catalogIdsKey.split(',') : []);
    const currentIds = urlTagIdsKey.split(',');
    const kept = currentIds.filter((id) => validIds.has(id));
    const removed = currentIds.length - kept.length;
    if (removed === 0) return;
    setRemovedTagsCount(removed);
    setParamsRef.current(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete('tag');
        for (const id of kept) next.append('tag', id);
        if (kept.length === 0) next.delete('match');
        return next;
      },
      { replace: true },
    );
  }, [catalogIdsKey, urlTagIdsKey]);

  const dismissRemovedTagsNotice = useCallback(() => setRemovedTagsCount(0), []);

  const updateUrl = useCallback(
    (updater: (current: Omit<AgentFilterValues, 'q'>) => Omit<AgentFilterValues, 'q'>) => {
      setRemovedTagsCount(0);
      setParamsRef.current(
        (prev) => {
          const current = parseAgentFilters(prev).values;
          const next = new URLSearchParams(prev);
          writeFilterParams(next, updater(current));
          return next;
        },
        { replace: true },
      );
    },
    [],
  );

  const setSearch = useCallback(
    (value: string) => {
      setRemovedTagsCount(0);
      setQInput(value);
    },
    [setQInput],
  );

  const setScope = useCallback(
    (scope: AgentScopeFilter) => {
      updateUrl((current) => ({ ...current, scope }));
    },
    [updateUrl],
  );

  const toggleTag = useCallback(
    (rawTagId: string) => {
      const tagId = rawTagId.toLowerCase();
      updateUrl((current) => {
        const exists = current.tagIds.includes(tagId);
        const tagIds = exists ? current.tagIds.filter((id) => id !== tagId) : [...current.tagIds, tagId];
        return { ...current, tagIds, untagged: false };
      });
    },
    [updateUrl],
  );

  const setTagIds = useCallback(
    (rawTagIds: readonly string[]) => {
      const tagIds = Array.from(new Set(rawTagIds.map((id) => id.toLowerCase())));
      updateUrl((current) => ({ ...current, tagIds, untagged: false }));
    },
    [updateUrl],
  );

  const setTagMode = useCallback(
    (tagMode: AgentTagMode) => {
      updateUrl((current) => ({ ...current, tagMode }));
    },
    [updateUrl],
  );

  const setUntagged = useCallback(
    (untagged: boolean) => {
      updateUrl((current) => ({
        ...current,
        untagged,
        tagIds: untagged ? [] : current.tagIds,
        tagMode: untagged ? 'and' : current.tagMode,
      }));
    },
    [updateUrl],
  );

  const clear = useCallback(() => {
    setRemovedTagsCount(0);
    setQInput('');
    setParamsRef.current(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const key of FILTER_KEYS) next.delete(key);
        return next;
      },
      { replace: true },
    );
  }, [setQInput]);

  const filters = useMemo<AgentFilterValues>(() => ({ ...urlFilters, q: qInput }), [urlFilters, qInput]);
  const hasActiveFilters = useMemo(() => hasActiveAgentFilters(filters), [filters]);

  return {
    filters,
    search: qInput,
    setSearch,
    setScope,
    toggleTag,
    setTagIds,
    setTagMode,
    setUntagged,
    clear,
    hasActiveFilters,
    removedTagsCount,
    dismissRemovedTagsNotice,
  };
}
