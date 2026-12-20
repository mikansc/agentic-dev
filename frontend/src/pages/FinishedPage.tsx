import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef } from 'react';
import { FinishedCard } from '../components/finished/FinishedCard';
import { FinishedFilters } from '../components/finished/FinishedFilters';
import { useProjectContext } from '../components/layout/ProjectContext';
import { Button, CardGrid, EmptyState, LoadingState, Notice, Row, Stack, Text } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useFinishedFilters } from '../hooks/useFinishedFilters';
import { queryKeys } from '../hooks/useWebSocket';
import { SECTION_LABELS } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import type { ArchivedCardFilters, ArchivedCardPage, TaskCard } from '../types/api';

export const PAGE_SIZE = 30;

/** Junta as páginas preservando a ordem e removendo cards repetidos entre elas. */
function uniqueCards(pages: ArchivedCardPage[] | undefined): TaskCard[] {
  const byId = new Map<string, TaskCard>();
  for (const page of pages ?? []) {
    for (const card of page.items) byId.set(card.id, card);
  }
  return [...byId.values()];
}

/** O endpoint de opções é calculado sobre todos os cards arquivados: tudo vazio significa projeto sem finalizados (D4). */
function isProjectWithoutFinishedCards(options: ArchivedCardFilters): boolean {
  return options.epics.length === 0 && options.requesters.length === 0 && !options.has_unrequested;
}

/**
 * The project's finalized (archived) cards across all boards and epics (UC041): a read-only,
 * responsive grid with server-side filters kept in the URL, infinite pagination and the total
 * announced to assistive technology.
 */
export function FinishedPage() {
  const { project, openCard } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.finished, project.name);
  const { filters, query: filterQuery, update, clear, hasActiveFilters } = useFinishedFilters();

  // As opções alimentam os selects; uma falha aqui não bloqueia a grade nem descarta a URL.
  const optionsQuery = useQuery({
    queryKey: queryKeys.archivedCardFilters(project.id),
    queryFn: () => api.getArchivedCardFilters(project.id),
  });

  const queryClient = useQueryClient();
  const archivedQueryKey = useMemo(
    () => queryKeys.archivedCards(project.id, filterQuery),
    [project.id, filterQuery],
  );
  const previousArchivedKey = useRef<readonly unknown[] | null>(null);

  const query = useInfiniteQuery({
    queryKey: archivedQueryKey,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listArchivedCards(project.id, { ...filterQuery, limit: PAGE_SIZE, offset: pageParam }),
    getNextPageParam: (lastPage) => lastPage.next_offset ?? undefined,
    refetchOnMount: 'always',
  });

  // Cada mudança de filtro começa em offset 0: a variante anterior perde as páginas acumuladas,
  // então voltar a ela não restaura páginas antigas nem refaz cada uma delas.
  useEffect(() => {
    const previous = previousArchivedKey.current;
    previousArchivedKey.current = archivedQueryKey;
    if (previous && JSON.stringify(previous) !== JSON.stringify(archivedQueryKey)) {
      queryClient.removeQueries({ queryKey: previous, exact: true });
    }
  }, [archivedQueryKey, queryClient]);

  const cards = useMemo(() => uniqueCards(query.data?.pages), [query.data]);
  const total = query.data?.pages.at(-1)?.total ?? 0;
  // Sem a resposta de opções não há como saber se o projeto tem finalizados: o fallback é o
  // estado de projeto vazio, para não oferecer "Limpar filtros" quando não se sabe se há cards.
  const projectHasFinishedCards =
    !!optionsQuery.data && !isProjectWithoutFinishedCards(optionsQuery.data);
  const filterEmpty = cards.length === 0 && hasActiveFilters && projectHasFinishedCards;

  // A failed next page or background refetch also sets `isError`; only a failure without any
  // loaded page replaces the content, so the grid, total and button already on screen stay visible.
  const errorNotice = (
    <Notice
      $tone="danger"
      role="alert"
      action={
        <Button
          type="button"
          $size="sm"
          onClick={() => void (query.isFetchNextPageError ? query.fetchNextPage() : query.refetch())}
          disabled={query.isFetching}
        >
          Tentar novamente
        </Button>
      }
    >
      {errorMessage(query.error) || 'Não foi possível carregar os cards finalizados.'}
    </Notice>
  );

  return (
    <Stack $gap={4}>
      <FinishedFilters filters={filters} options={optionsQuery.data} onChange={update} />
      {query.isLoading ? (
        <LoadingState label="Carregando cards finalizados…" />
      ) : query.isError && query.data === undefined ? (
        errorNotice
      ) : cards.length === 0 && optionsQuery.isPending ? (
        <LoadingState label="Carregando cards finalizados…" />
      ) : (
        <>
          <Text as="p" $size="sm" $tone="muted" role="status" aria-live="polite" data-testid="finished-total">
            {total} {total === 1 ? 'card finalizado' : 'cards finalizados'}
          </Text>
          {query.isError && errorNotice}
          {cards.length === 0 ? (
            filterEmpty ? (
              <EmptyState
                title="Nenhum card encontrado"
                description="Nenhum card finalizado corresponde aos filtros aplicados."
                action={
                  <Button type="button" onClick={clear}>
                    Limpar filtros
                  </Button>
                }
              />
            ) : (
              <EmptyState
                title="Nenhum card finalizado"
                description="Os cards arquivados do projeto aparecerão aqui, de todos os quadros e épicos."
              />
            )
          ) : (
            <CardGrid aria-label="Cards finalizados" $gap={3}>
              {cards.map((card) => (
                <FinishedCard key={card.id} card={card} onOpen={openCard} />
              ))}
            </CardGrid>
          )}
          {query.hasNextPage && (
            <Row $justify="center">
              <Button type="button" onClick={() => void query.fetchNextPage()} disabled={query.isFetchingNextPage}>
                {query.isFetchingNextPage ? 'Carregando…' : 'Carregar mais'}
              </Button>
            </Row>
          )}
        </>
      )}
    </Stack>
  );
}
