import { useInfiniteQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel } from '../../styles/ui';
import { relativeTime } from './ideaState';
import { IdeaStatusBadge } from './IdeaStatusBadge';

const PAGE = 50;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
`;

const Item = styled(Link)`
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
`;

const Title = styled.span`
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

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
          revisa e transforma em Entrega.
        </Muted>
      ) : (
        <List aria-label="Ideias">
          {items.map((idea) => (
            <li key={idea.id}>
              <Item to={ideaPath(projectId, idea.id)}>
                <Title>{idea.title}</Title>
                {idea.has_active_turn && <Muted>Pensando…</Muted>}
                <IdeaStatusBadge status={idea.status} />
                <Muted title={new Date(idea.updated_at).toLocaleString('pt-BR')}>{relativeTime(idea.updated_at)}</Muted>
              </Item>
            </li>
          ))}
        </List>
      )}
      {ideas.hasNextPage && (
        <Button type="button" style={{ marginTop: 8 }} onClick={() => void ideas.fetchNextPage()} disabled={ideas.isFetchingNextPage}>
          Carregar mais
        </Button>
      )}
    </Panel>
  );
}
