import { projectPath } from '../../routes/paths';
import type { ActivityItem, ActivityState } from '../../types/api';
import { EmptyState, InsetCard, Muted, PlainList, SmartLink, Stack, StatusDotBadge, Text, type StatusTone } from '../ui';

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
    <PlainList $gap={2}>
      {items.map((item) => (
        <li key={item.id}>
          <InsetCard as={SmartLink} to={projectPath(item.project_id)} $interactive $row $align="center" $gap={3}>
            <Stack $gap={1} style={{ flex: 1, minWidth: 0 }}>
              <Text $size="base" $weight={600} $truncate>
                {item.title}
              </Text>
              <Muted>{item.project_name}</Muted>
            </Stack>
            <StatusDotBadge $tone={STATE_TONE[item.state]} $pulse={item.state === 'running'}>
              {STATE_LABEL[item.state]}
            </StatusDotBadge>
          </InsetCard>
        </li>
      ))}
    </PlainList>
  );
}
