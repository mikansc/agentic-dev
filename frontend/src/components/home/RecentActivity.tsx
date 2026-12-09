import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import type { ActivityItem, ActivityState } from '../../types/api';
import { EmptyState, Muted, StatusDotBadge, type StatusTone } from '../ui';

/** Semantic tone per activity state (never decoration). */
export const STATE_TONE: Record<ActivityState, StatusTone> = {
  running: 'info',
  queued: 'warning',
  failed: 'danger',
  success: 'success',
  cancelled: 'neutral',
  ready_for_review: 'info',
};

export const STATE_LABEL: Record<ActivityState, string> = {
  running: 'Em execução',
  queued: 'Na fila',
  failed: 'Falhou',
  success: 'Concluído',
  cancelled: 'Cancelado',
  ready_for_review: 'Em revisão',
};

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
`;

const Row = styled.li`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: ${({ theme }) => theme.space(3)};
  padding: ${({ theme }) => theme.space(2)} 0;
  border-top: 1px solid ${({ theme }) => theme.colors.border};
  &:first-child { border-top: none; }
`;

const Link2 = styled(Link)`
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  color: inherit;
  text-decoration: none;
  &:hover strong { color: ${({ theme }) => theme.colors.primary}; }
`;

const Title = styled.strong`
  font-size: ${({ theme }) => theme.fontSize.base};
  font-weight: 600;
  color: ${({ theme }) => theme.colors.text};
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

interface Props {
  items: ActivityItem[];
}

/** The home's recent-activity feed: the last cards that changed state across the user's projects. */
export function RecentActivity({ items }: Props) {
  if (items.length === 0) {
    return (
      <EmptyState
        title="Sem atividade recente"
        description="Cards em execução, na fila ou com falha aparecem aqui assim que os agentes rodarem."
      />
    );
  }
  return (
    <List>
      {items.map((item) => (
        <Row key={item.id}>
          <Link2 to={projectPath(item.project_id)}>
            <Title>{item.title}</Title>
            <Muted>{item.project_name}</Muted>
          </Link2>
          <StatusDotBadge $tone={STATE_TONE[item.state]} $pulse={item.state === 'running'}>
            {STATE_LABEL[item.state]}
          </StatusDotBadge>
        </Row>
      ))}
    </List>
  );
}
