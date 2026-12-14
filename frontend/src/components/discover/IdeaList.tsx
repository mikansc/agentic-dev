import { useInfiniteQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, InsetCard, Muted, Panel, PlainList, Text } from '../ui';
import { relativeTime } from './ideaState';
import { IdeaStatusBadge } from './IdeaStatusBadge';

const PAGE = 50;

/** The project's ideas, most recent activity first. */
export function IdeaList({ projectId }: { projectId: string }) {
  const ideas = useInfiniteQuery({
    queryKey: queryKeys.ideas(projectId),
    queryFn: ({ pageParam }) => api.listIdeas(projectId, { limit: PAGE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
  });

  if (ideas.error) return <ErrorText>{errorMessage(ideas.error)}</ErrorText>;
  if (ideas.isLoading) return <Muted>Carregando ideias…</Muted>;
  const items = ideas.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <Panel>
      <h2 style={{ margin: '0 0 8px', fontSize: 15 }}>Ideias</h2>
      {items.length === 0 ? (
        <Muted data-testid="ideas-empty">
          Nenhuma ideia ainda. Descreva uma ideia acima: o agente faz perguntas sobre ela até virar um PRD, que você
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
                <Text $truncate style={{ flex: 1 }}>
                  {idea.title}
                </Text>
                {idea.has_active_turn && <Muted>Pensando…</Muted>}
                <IdeaStatusBadge status={idea.status} />
                <Muted title={new Date(idea.updated_at).toLocaleString('pt-BR')}>{relativeTime(idea.updated_at)}</Muted>
              </InsetCard>
            </li>
          ))}
        </PlainList>
      )}
      {ideas.hasNextPage && (
        <Button type="button" style={{ marginTop: 8 }} onClick={() => void ideas.fetchNextPage()} disabled={ideas.isFetchingNextPage}>
          Carregar mais
        </Button>
      )}
    </Panel>
  );
}
