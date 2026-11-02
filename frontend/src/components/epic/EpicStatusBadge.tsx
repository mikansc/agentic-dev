import styled from 'styled-components';
import type { EpicStatus } from '../../types/api';

export const EPIC_STATUS_LABELS: Record<EpicStatus, string> = {
  planning: 'Planejamento',
  preparing: 'Preparando',
  prepare_failed: 'Falha na preparação',
  executing: 'Em execução',
  ready_for_merge: 'Aguardando merge',
  completed: 'Concluído',
};

const Badge = styled.span<{ $tone: 'neutral' | 'progress' | 'danger' | 'done' }>`
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
  border: 1px solid ${({ theme }) => theme.colors.border};
  color: ${({ $tone, theme }) =>
    $tone === 'danger' ? theme.colors.danger : $tone === 'done' ? theme.colors.success : theme.colors.text};
  background: ${({ $tone, theme }) => ($tone === 'progress' ? theme.colors.primaryMuted : 'transparent')};
`;

const TONES: Record<EpicStatus, 'neutral' | 'progress' | 'danger' | 'done'> = {
  planning: 'neutral',
  preparing: 'progress',
  prepare_failed: 'danger',
  executing: 'progress',
  ready_for_merge: 'progress',
  completed: 'done',
};

/** The epic's state (feature 029); archived epics say so instead. */
export function EpicStatusBadge({ status, archived = false }: { status: EpicStatus; archived?: boolean }) {
  if (archived) return <Badge $tone="neutral">Arquivado</Badge>;
  return <Badge $tone={TONES[status]}>{EPIC_STATUS_LABELS[status]}</Badge>;
}
