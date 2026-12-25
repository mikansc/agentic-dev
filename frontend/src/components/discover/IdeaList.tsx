import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef } from 'react';
import { Link, useLocation } from 'react-router';
import styled from 'styled-components';
import { useIdeaFilters } from '../../hooks/useIdeaFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { discoverState, ideaPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import type { IdeaPage, IdeaSummary } from '../../types/api';
import { Button, EmptyState, InsetCard, LoadingState, Muted, Notice, Panel, PlainList, Text } from '../ui';
import { IdeaFilters } from './IdeaFilters';
import { relativeTime } from './ideaState';
import { IdeaStatusBadge } from './IdeaStatusBadge';

const PAGE = 50;

const IdeasHeading = styled(Text).attrs({ as: 'h2' })`
  margin: 0 0 ${({ theme }) => theme.space(2)};
  font-size: ${({ theme }) => theme.fontSize.lg};
`;

const LoadMoreButton = styled(Button)`
  margin-top: ${({ theme }) => theme.space(2)};
`;

/** Joins the pages keeping the order and dropping ideas repeated across them (offset paging can overlap). */
function uniqueIdeas(pages: IdeaPage[] | undefined): IdeaSummary[] {
  const byId = new Map<string, IdeaSummary>();
  for (const page of pages ?? []) {
    for (const idea of page.items) byId.set(idea.id, idea);
  }
  return [...byId.values()];
}

/** The project's ideas, most recent activity first, filtered by situation and title. */
export function IdeaList({ projectId }: { projectId: string }) {
  const location = useLocation();
  const { filters, query, setSearch, setStatuses, clear } = useIdeaFilters();
  const queryClient = useQueryClient();
  const ideasKey = useMemo(() => queryKeys.ideas(projectId, query), [projectId, query]);
  const previousKey = useRef<readonly unknown[] | null>(null);

  const ideas = useInfiniteQuery({
    queryKey: ideasKey,
    queryFn: ({ pageParam }) => api.listIdeas(projectId, { ...query, limit: PAGE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    refetchOnMount: 'always',
  });

  // Each filter change restarts at offset 0: the previous variant drops its accumulated pages, so
  // going back to it does not restore old pages nor refetch each one.
  useEffect(() => {
    const previous = previousKey.current;
    previousKey.current = ideasKey;
    if (previous && JSON.stringify(previous) !== JSON.stringify(ideasKey)) {
      queryClient.removeQueries({ queryKey: previous, exact: true });
    }
  }, [ideasKey, queryClient]);

  const items = useMemo(() => uniqueIdeas(ideas.data?.pages), [ideas.data]);
  const total = ideas.data?.pages.at(-1)?.total ?? 0;
  // The project's own count (ignoring filters) tells an empty project from a filter without results.
  const projectTotal = ideas.data?.pages.at(-1)?.project_total ?? 0;
  const firstLoadFailed = ideas.isError && ideas.data === undefined;

  // A failed next page or background refetch also sets `isError` but keeps `data`: only a failure
  // without any loaded page replaces the content, so list, total and button stay on screen.
  const errorNotice = (
    <Notice
      $tone="danger"
      role="alert"
      action={
        <Button
          type="button"
          $size="sm"
          onClick={() => void (ideas.isFetchNextPageError ? ideas.fetchNextPage() : ideas.refetch())}
          disabled={ideas.isFetching}
        >
          Tentar novamente
        </Button>
      }
    >
      {errorMessage(ideas.error) || 'Não foi possível carregar as ideias.'}
    </Notice>
  );

  return (
    <Panel>
      <IdeasHeading>Ideias</IdeasHeading>
      <IdeaFilters filters={filters} onSearchChange={setSearch} onStatusChange={setStatuses} />
      {ideas.isLoading ? (
        <LoadingState label="Carregando ideias…" />
      ) : firstLoadFailed ? (
        errorNotice
      ) : (
        <>
          <Text as="p" $size="sm" $tone="muted" role="status" aria-live="polite" data-testid="ideas-total">
            {total} {total === 1 ? 'ideia' : 'ideias'}
          </Text>
          {items.length === 0 && projectTotal > 0 ? (
            <EmptyState
              title="Nenhuma ideia encontrada"
              description="Nenhuma ideia corresponde aos filtros aplicados."
              action={
                <Button type="button" onClick={clear}>
                  Limpar filtros
                </Button>
              }
            />
          ) : items.length === 0 ? (
            <Muted data-testid="ideas-empty">
              Nenhuma ideia ainda. Descreva uma ideia acima e registre-a: ela fica em Aguardando refinamento, sem
              acionar o agente. Depois, na tela da ideia, inicie o refinamento: o agente faz perguntas até virar um PRD,
              que você revisa e transforma em épico.
            </Muted>
          ) : (
            <PlainList aria-label="Ideias" $gap={0}>
              {items.map((idea) => (
                <li key={idea.id}>
                  <InsetCard
                    as={Link}
                    to={ideaPath(projectId, idea.id)}
                    state={discoverState(location.search)}
                    $row
                    $align="center"
                    $gap={3}
                    $padding={3}
                    $radius="sm"
                    $surface="surface"
                    $interactive
                  >
                    <Text $truncate $flex={1}>
                      {idea.title}
                    </Text>
                    {idea.status === 'refining' && idea.has_active_turn && <Muted>Pensando…</Muted>}
                    <IdeaStatusBadge status={idea.status} />
                    <Muted title={new Date(idea.updated_at).toLocaleString('pt-BR')}>
                      {relativeTime(idea.updated_at)}
                    </Muted>
                  </InsetCard>
                </li>
              ))}
            </PlainList>
          )}
          {ideas.isError && errorNotice}
          {ideas.hasNextPage && (
            <LoadMoreButton
              type="button"
              onClick={() => void ideas.fetchNextPage()}
              disabled={ideas.isFetchingNextPage}
            >
              {ideas.isFetchingNextPage ? 'Carregando…' : 'Carregar mais'}
            </LoadMoreButton>
          )}
        </>
      )}
    </Panel>
  );
}
