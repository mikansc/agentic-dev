import type { IdeaStatus } from '../../types/api';
import { StatusDotBadge, type StatusTone } from '../ui';
import { IDEA_STATUS_LABELS } from './ideaState';

const TONES: Record<IdeaStatus, StatusTone> = {
  awaiting: 'warning',
  refining: 'info',
  closed: 'success',
  discarded: 'neutral',
};

export function IdeaStatusBadge({ status }: { status: IdeaStatus }) {
  return (
    <StatusDotBadge $tone={TONES[status]} data-status={status}>
      {IDEA_STATUS_LABELS[status]}
    </StatusDotBadge>
  );
}
