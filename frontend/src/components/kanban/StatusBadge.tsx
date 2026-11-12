import styled, { keyframes, type DefaultTheme } from 'styled-components';
import type { CardStatus } from '../../types/api';

const LABELS: Record<CardStatus, string> = {
  idle: 'Idle',
  queued: 'Aguardando runner',
  waiting_slot: 'Aguardando vaga',
  running: 'Executando',
  ready_for_review: 'Pronto p/ revisão',
  success: 'Concluído',
  failed: 'Falhou',
  runner_disconnected: 'Runner desconectado',
  cancelled: 'Cancelado',
};

function color(status: CardStatus, theme: DefaultTheme): string {
  switch (status) {
    case 'running':
      return theme.colors.info;
    case 'success':
    case 'ready_for_review':
      return theme.colors.success;
    case 'failed':
    case 'runner_disconnected':
      return theme.colors.danger;
    case 'queued':
    case 'waiting_slot':
    case 'cancelled':
      return theme.colors.warning;
    default:
      return theme.colors.textMuted;
  }
}

const pulse = keyframes`50% { opacity: 0.35; }`;

const Badge = styled.span<{ $status: CardStatus }>`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 500;
  color: ${({ $status, theme }) => color($status, theme)};
  &::before {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    animation: ${({ $status }) => ($status === 'running' ? pulse : 'none')} 1.2s ease-in-out infinite;
  }
`;

export const WAITING_SLOT_HINT =
  'Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.';

/** Notice of an epic job waiting for a runner slot (features 028 and 029), e.g. "Aguardando vaga — posição 2 na fila". */
export function stageWaitingText(queuePosition: number | null | undefined): string {
  return queuePosition ? `${LABELS.waiting_slot} — posição ${queuePosition} na fila` : LABELS.waiting_slot;
}

/** Label of a status; a card waiting for a slot shows its position in the owner's queue, e.g.
 * "Aguardando vaga (posição 1)" — the owner's machines serve all their projects (AD-137). */
export function statusLabel(status: CardStatus, queuePosition?: number | null): string {
  if (status === 'waiting_slot' && queuePosition) {
    return `${LABELS.waiting_slot} (posição ${queuePosition})`;
  }
  return LABELS[status];
}

interface Props {
  status: CardStatus;
  /** Position in the owner's slot queue (features 028 and AD-137); only used with `waiting_slot`. */
  queuePosition?: number | null;
}

export function StatusBadge({ status, queuePosition }: Props) {
  return (
    <Badge $status={status} data-status={status} title={status === 'waiting_slot' ? WAITING_SLOT_HINT : undefined}>
      {statusLabel(status, queuePosition)}
    </Badge>
  );
}
