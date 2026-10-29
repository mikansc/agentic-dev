import styled, { type DefaultTheme } from 'styled-components';
import type { IdeaStatus } from '../../types/api';
import { IDEA_STATUS_LABELS } from './ideaState';

function color(status: IdeaStatus, theme: DefaultTheme): string {
  if (status === 'refining') return theme.colors.info;
  if (status === 'closed') return theme.colors.success;
  return theme.colors.textMuted;
}

const Badge = styled.span<{ $status: IdeaStatus }>`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
  color: ${({ $status, theme }) => color($status, theme)};
  &::before {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
  }
`;

export function IdeaStatusBadge({ status }: { status: IdeaStatus }) {
  return (
    <Badge $status={status} data-status={status}>
      {IDEA_STATUS_LABELS[status]}
    </Badge>
  );
}
