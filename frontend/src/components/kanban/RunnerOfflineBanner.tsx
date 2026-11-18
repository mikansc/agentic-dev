import { useMutation, useQuery } from '@tanstack/react-query';
import { useContext } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useCurrentUserId } from '../../hooks/useCurrentUsername';
import { useMyRunners } from '../../hooks/useMyRunners';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath, RUNNER_PATH } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText } from '../../styles/ui';
import { ProjectContext } from '../layout/ProjectLayout';
import type { TaskCard } from '../../types/api';

export const RUNNER_OFFLINE_TEXT = 'Seu runner está offline: estes cards não vão iniciar.';
export const RUNNER_OFFLINE_LINK = 'Ver como iniciar o runner';
export const CLONE_MISSING_TEXT = 'O projeto não está clonado nas suas máquinas online: estes cards aguardam o clone.';
export const CLONE_MISSING_LINK = 'Ver o clone nas propriedades';
export const CLONE_REVIEW_LABEL = 'Revisar pedido de clone';
export const CLONE_RESCAN_LABEL = 'Verificar agora';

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

/** Whether the current user has cards in `status` (`queued` by default): `waiting_slot` never counts (D13). */
export function hasOwnQueuedCards(
  cards: TaskCard[] | undefined,
  currentUserId: string | undefined,
  status: 'queued' | 'waiting_clone' = 'queued',
): boolean {
  if (!cards || !currentUserId) return false;
  return cards.some((card) => card.status === status && card.requested_by?.id === currentUserId);
}

interface Props {
  projectId: string;
  boardId: string;
  epicId?: string;
}

/**
 * Warns that the user's own queued cards will not start while none of their runners is online (D13), or, with a
 * runner online, that their cards wait for the project's clone (epic 3a00a718, D12): two different situations.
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
  const reviewClone = useContext(ProjectContext)?.reviewClone;
  // Same query as the confirmation modal: the banner reopens it while the request waits (D12).
  const pendingClone = useQuery({
    queryKey: queryKeys.pendingClone(projectId),
    queryFn: () => api.getPendingClone(projectId),
    enabled: Boolean(anyOnline && hasOwnQueuedCards(board.data, currentUserId, 'waiting_clone')),
  });
  // "Verificar agora" (RF-26, RF-28): every online machine of the user scans its root now; a clone made by hand
  // then lets these cards go on, and the banner goes away with their CARD_UPDATED (RF-27).
  const rescan = useMutation({
    mutationFn: () =>
      Promise.all((runners ?? []).filter((r) => r.online).map((r) => api.rescanMachine(projectId, r.id))),
  });
  // Waits for the runner list: unknown is not offline.
  if (!runners) return null;
  if (anyOnline) {
    if (!hasOwnQueuedCards(board.data, currentUserId, 'waiting_clone')) return null;
    return (
      <Banner role="status" data-testid="clone-missing-banner">
        {CLONE_MISSING_TEXT}
        {pendingClone.data && reviewClone && (
          <Button type="button" onClick={reviewClone}>
            {CLONE_REVIEW_LABEL}
          </Button>
        )}
        <Button type="button" disabled={rescan.isPending} onClick={() => rescan.mutate()}>
          {CLONE_RESCAN_LABEL}
        </Button>
        <Link to={projectSettingsPath(projectId)}>{CLONE_MISSING_LINK}</Link>
        {rescan.error && <ErrorText as="span" role="alert">{errorMessage(rescan.error)}</ErrorText>}
      </Banner>
    );
  }
  if (!hasOwnQueuedCards(board.data, currentUserId)) return null;
  return (
    <Banner role="status" data-testid="runner-offline-banner">
      {RUNNER_OFFLINE_TEXT}
      <Link to={RUNNER_PATH}>{RUNNER_OFFLINE_LINK}</Link>
    </Banner>
  );
}
