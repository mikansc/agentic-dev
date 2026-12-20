import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import type { ArchivedCardQuery } from '../types/api';
import { browserTimeZone } from './useUsageFilters';

/** Atraso antes de gravar a busca na URL e consultar o servidor. */
export const FINISHED_SEARCH_DEBOUNCE_MS = 400;

export interface FinishedFilterValues {
  q: string;
  from: string;
  to: string;
  /** UUID de um épico, `none` para avulsos ou null para todos. */
  epic: string | null;
  /** UUID de um solicitante, `none` para cards sem usuário ou null para todos. */
  user: string | null;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const FILTER_KEYS = ['q', 'from', 'to', 'epic', 'user'] as const;

/** `YYYY-MM-DD` que existe no calendário. */
function isValidDate(value: string): boolean {
  if (!DATE.test(value)) return false;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  if (year < 1) return false;
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(0, 0, 0, 0);
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}

/** Lê `epic`/`user` da URL: aceita `none` ou UUID e descarta qualquer outro valor. */
function parseFilterValue(raw: string | null): string | null {
  if (!raw) return null;
  if (raw === 'none') return 'none';
  return UUID.test(raw) ? raw.toLowerCase() : null;
}

/** Normaliza os parâmetros da URL; valores malformados são descartados sem quebrar a tela. */
export function parseFinishedFilters(params: URLSearchParams): FinishedFilterValues {
  const rawFrom = params.get('from');
  const rawTo = params.get('to');
  return {
    q: params.get('q') ?? '',
    from: rawFrom && isValidDate(rawFrom) ? rawFrom : '',
    to: rawTo && isValidDate(rawTo) ? rawTo : '',
    epic: parseFilterValue(params.get('epic')),
    user: parseFilterValue(params.get('user')),
  };
}

/** O período está invertido quando os dois limites existem e o inicial é posterior ao final. */
export function isInvertedRange(filters: Pick<FinishedFilterValues, 'from' | 'to'>): boolean {
  return !!filters.from && !!filters.to && filters.from > filters.to;
}

/** Existe algum filtro ativo (busca não vazia, período, épico ou usuário). */
export function hasActiveFinishedFilters(filters: FinishedFilterValues): boolean {
  return !!filters.q.trim() || !!filters.from || !!filters.to || !!filters.epic || !!filters.user;
}

/**
 * Converte os filtros da URL no contrato do endpoint paginado: `epic` vira `epic_id`, `user` vira
 * `requested_by_id`, `tz` só acompanha datas e um período invertido é omitido por inteiro.
 */
export function toArchivedCardQuery(filters: FinishedFilterValues): ArchivedCardQuery {
  const query: ArchivedCardQuery = {};
  const q = filters.q.trim();
  if (q) query.q = q;
  if (!isInvertedRange(filters)) {
    if (filters.from) query.from = filters.from;
    if (filters.to) query.to = filters.to;
    if (filters.from || filters.to) query.tz = browserTimeZone();
  }
  if (filters.epic) query.epic_id = filters.epic;
  if (filters.user) query.requested_by_id = filters.user;
  return query;
}

/**
 * Filtros da seção Finalizados (D8): leitura e gravação de `q`, `from`, `to`, `epic` e `user` na
 * URL, preservando os demais parâmetros e usando `replace`. A busca tem valor imediato para o
 * campo (`filters.q`) e só é gravada/consultada após 400 ms de debounce (`query`).
 */
export function useFinishedFilters() {
  const [params, setParams] = useSearchParams();
  // `useSearchParams` recria o setter a cada mudança de URL; o debounce lê o atual por ref para
  // não reiniciar a contagem quando outro filtro muda.
  const setParamsRef = useRef(setParams);
  useEffect(() => {
    setParamsRef.current = setParams;
  }, [setParams]);
  const urlFilters = useMemo(() => parseFinishedFilters(params), [params]);
  const urlQKey = String(urlFilters.q);
  const [qInput, setQInput] = useState(urlQKey);
  // Último valor de `q` gravado por este hook: evita reinterpretar o eco da própria gravação como
  // uma navegação externa e descartar o que o usuário continuou digitando.
  const writtenQ = useRef<string | null>(null);

  useEffect(() => {
    if (writtenQ.current === urlQKey) {
      writtenQ.current = null;
      return;
    }
    setQInput(urlQKey);
  }, [urlQKey]);

  useEffect(() => {
    if (qInput === urlQKey) return;
    const timer = setTimeout(() => {
      writtenQ.current = qInput;
      setParamsRef.current(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (qInput) next.set('q', qInput);
          else next.delete('q');
          return next;
        },
        { replace: true },
      );
    }, FINISHED_SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [qInput, urlQKey]);

  const update = useCallback(
    (patch: Partial<FinishedFilterValues>) => {
      if (typeof patch.q === 'string') setQInput(patch.q);
      const keys = FILTER_KEYS.filter((key) => key !== 'q' && key in patch);
      if (keys.length === 0) return;
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const key of keys) {
            const value = patch[key];
            if (value) next.set(key, value);
            else next.delete(key);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const clear = useCallback(() => {
    setQInput('');
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const key of FILTER_KEYS) next.delete(key);
        return next;
      },
      { replace: true },
    );
  }, [setParams]);

  const filters = useMemo<FinishedFilterValues>(() => ({ ...urlFilters, q: qInput }), [urlFilters, qInput]);
  const query = useMemo(() => toArchivedCardQuery(urlFilters), [urlFilters]);

  return {
    /** Valores exibidos nos campos: `q` é o texto imediato; os demais vêm da URL. */
    filters,
    /** Texto imediato da busca (o mesmo de `filters.q`). */
    search: qInput,
    setSearch: setQInput,
    /** Filtros aplicados no servidor (sem o texto ainda não debounced). */
    query,
    update,
    clear,
    invalidRange: isInvertedRange(urlFilters),
    hasActiveFilters: hasActiveFinishedFilters(urlFilters),
  };
}
