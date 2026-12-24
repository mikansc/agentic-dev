import { useInfiniteQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, InsetCard, Muted, Notice, Panel, PlainList, Text } from '../ui';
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

/** The project's ideas, most recent activity first. */
export function IdeaList({ projectId }: { projectId: string }) {
  const ideas = useInfiniteQuery({
    queryKey: queryKeys.ideas(projectId),
    queryFn: ({ pageParam }) => api.listIdeas(projectId, { limit: PAGE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
  });

  // A next-page or background refetch failure keeps `data`: only a failed first load replaces the list.
  if (ideas.isError && ideas.data === undefined) return <ErrorText>{errorMessage(ideas.error)}</ErrorText>;
  if (ideas.isLoading) return <Muted>Carregando ideias…</Muted>;
  const items = ideas.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <Panel>
      <IdeasHeading>Ideias</IdeasHeading>
      {items.length === 0 ? (
        <Muted data-testid="ideas-empty">
          Nenhuma ideia ainda. Descreva uma ideia acima e registre-a: ela fica em Aguardando refinamento, sem acionar o
          agente. Depois, na tela da ideia, inicie o refinamento: o agente faz perguntas até virar um PRD, que você
          revisa e transforma em épico.
        </Muted>
      ) : (
        <PlainList aria-label="Ideias" $gap={0}>
          {items.map((idea) => (
            <li key={idea.id}>
              <InsetCard
                as={Link}
                to={ideaPath(projectId, idea.id)}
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
                <Muted title={new Date(idea.updated_at).toLocaleString('pt-BR')}>{relativeTime(idea.updated_at)}</Muted>
              </InsetCard>
            </li>
          ))}
        </PlainList>
      )}
      {ideas.isError && (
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
          {errorMessage(ideas.error)}
        </Notice>
      )}
      {ideas.hasNextPage && (
        <LoadMoreButton type="button" onClick={() => void ideas.fetchNextPage()} disabled={ideas.isFetchingNextPage}>
          Carregar mais
        </LoadMoreButton>
      )}
    </Panel>
  );
}
