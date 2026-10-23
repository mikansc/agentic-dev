import styled, { keyframes, type DefaultTheme } from 'styled-components';
import type { CardStatus } from '../../types/api';

const LABELS: Record<CardStatus, string> = {
  idle: 'Idle',
  queued: 'Aguardando runner',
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

export function StatusBadge({ status }: { status: CardStatus }) {
  return (
    <Badge $status={status} data-status={status}>
      {LABELS[status]}
    </Badge>
  );
}
