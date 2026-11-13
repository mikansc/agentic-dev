import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useCurrentUserId } from '../../hooks/useCurrentUsername';
import { useMyRunners } from '../../hooks/useMyRunners';
import { queryKeys } from '../../hooks/useWebSocket';
import { RUNNER_PATH } from '../../routes/paths';
import { api } from '../../services/api';
import type { TaskCard } from '../../types/api';

export const RUNNER_OFFLINE_TEXT = 'Seu runner está offline: estes cards não vão iniciar.';
export const RUNNER_OFFLINE_LINK = 'Ver como iniciar o runner';

const Banner = styled.p`
  margin: 0 0 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.warning};
  color: ${({ theme }) => theme.colors.warning};
  a { color: inherit; font-weight: 500; }
`;

/** Whether the current user has cards stuck in `queued`: `waiting_slot` does not count (D13). */
export function hasOwnQueuedCards(cards: TaskCard[] | undefined, currentUserId: string | undefined): boolean {
  if (!cards || !currentUserId) return false;
  return cards.some((card) => card.status === 'queued' && card.requested_by?.id === currentUserId);
}

interface Props {
  projectId: string;
  boardId: string;
  epicId?: string;
}

/**
 * Warns that the user's own queued cards will not start while none of their runners is online (D13).
 * Reads the board's own query (same key as the Board, so card events update both) and the runner list
 * that RUNNER_STATUS refreshes, so it shows and hides without a reload.
 */
export function RunnerOfflineBanner({ projectId, boardId, epicId }: Props) {
  const board = useQuery({
    queryKey: queryKeys.board(projectId, boardId, epicId),
    queryFn: () => api.getBoard(projectId, boardId, epicId),
  });
  const currentUserId = useCurrentUserId();
  const { runners, anyOnline } = useMyRunners();
  // Waits for the runner list: unknown is not offline.
  if (!runners || anyOnline || !hasOwnQueuedCards(board.data, currentUserId)) return null;
  return (
    <Banner role="status" data-testid="runner-offline-banner">
      {RUNNER_OFFLINE_TEXT}
      <Link to={RUNNER_PATH}>{RUNNER_OFFLINE_LINK}</Link>
    </Banner>
  );
}
