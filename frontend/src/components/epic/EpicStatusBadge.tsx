import type { EpicStatus } from '../../types/api';
import { Badge, type BadgeTone, type BadgeVariant } from '../ui';

export const EPIC_STATUS_LABELS: Record<EpicStatus, string> = {
  planning: 'Planejamento',
  preparing: 'Preparando',
  prepare_failed: 'Falha na preparação',
  executing: 'Em execução',
  ready_for_merge: 'Aguardando merge',
  completed: 'Concluído',
};

const TONES: Record<EpicStatus, { $tone: BadgeTone; $variant: BadgeVariant }> = {
  planning: { $tone: 'neutral', $variant: 'outline' },
  preparing: { $tone: 'primary', $variant: 'subtle' },
  prepare_failed: { $tone: 'danger', $variant: 'outline' },
  executing: { $tone: 'primary', $variant: 'subtle' },
  ready_for_merge: { $tone: 'primary', $variant: 'subtle' },
  completed: { $tone: 'success', $variant: 'outline' },
};

/** The epic's state (feature 029); archived epics say so instead. */
export function EpicStatusBadge({ status, archived = false }: { status: EpicStatus; archived?: boolean }) {
  if (archived) {
    return (
      <Badge $size="md" $tone="neutral" $variant="outline">
        Arquivado
      </Badge>
    );
  }
  const tone = TONES[status];
  return (
    <Badge $size="md" $tone={tone.$tone} $variant={tone.$variant}>
      {EPIC_STATUS_LABELS[status]}
    </Badge>
  );
}
