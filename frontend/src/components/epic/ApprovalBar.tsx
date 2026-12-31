import { useMutation, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode } from '../../services/api';
import { Button, DividedSection, ErrorText, Muted, Notice, Row } from '../ui';
import type { Epic, EpicStatus, ReviewItem } from '../../types/api';
import { ApproveDialog } from './ApproveDialog';
import { technicalError } from './TechnicalChat';

/** Statuses an epic can be sent back to review from (FR-020). */
export const REVIEWABLE: EpicStatus[] = ['planning', 'executing', 'prepare_failed'];
export const STALE_TEXT = 'O épico técnico mudou; recarregue.';
export const INVALIDATES_TEXT = 'Enviar invalida a aprovação; os cards existentes não mudam.';
export const BLOCKED_IN_REVIEW_TEXT =
  'Aprovação e revisão bloqueadas: o produto do épico está em revisão até o PRD novo ser confirmado.';

/** Whether the user can approve or send decisions to review now. */
export function canDecide(epic: Epic): boolean {
  return !epic.archived_at && !epic.open_round && epic.technical_revision > 0 && REVIEWABLE.includes(epic.status);
}

interface Props {
  epic: Epic;
  /** Decisions marked Revisar, with their comments. */
  inReview: ReviewItem[];
  /** The choices were sent: the draft can go. */
  onSent: () => void;
}

/**
 * One button for the technical epic (FR-015): "Aprovar épico" when every decision is Aprovado, "Enviar N para
 * revisão" otherwise. Both send the revision the user saw; a stale one asks to reload.
 */
export function ApprovalBar({ epic, inReview, onSent }: Props) {
  const queryClient = useQueryClient();
  const [approving, setApproving] = useState(false);
  const epicKey = queryKeys.epic(epic.project_id, epic.id);
  const applied = (next: Epic) => {
    queryClient.setQueryData(epicKey, next);
    void queryClient.invalidateQueries({ queryKey: queryKeys.epics(epic.project_id) });
    onSent();
  };
  const review = useMutation({
    mutationFn: () => api.reviewTechnical(epic.project_id, epic.id, epic.technical_revision, inReview),
    onSuccess: applied,
  });
  const confirm = useMutation({
    mutationFn: () => api.confirmTechnicalChanges(epic.project_id, epic.id, epic.technical_revision),
    onSuccess: applied,
  });
  const approve = useMutation({
    mutationFn: (boardId: string) => api.approveEpic(epic.project_id, epic.id, epic.technical_revision, boardId),
    onSuccess: (next) => {
      setApproving(false);
      applied(next);
    },
    // A stale revision is explained on the bar, with its reload button.
    onError: (err) => {
      if (errorCode(err) === 'technical_changed') setApproving(false);
    },
  });

  const approved = epic.approved_at != null && epic.approved_revision === epic.technical_revision;
  const error = review.error ?? approve.error ?? confirm.error;
  const stale = errorCode(error) === 'technical_changed';
  const reload = () => {
    review.reset();
    approve.reset();
    confirm.reset();
    void queryClient.invalidateQueries({ queryKey: epicKey });
  };
  const count = inReview.length;
  // After the approval, decisions proposed since then are "pending" (AD-509): they can be confirmed together or
  // adjusted alone without losing the approval; marking an approved one keeps the traditional review.
  const afterApproval = epic.approved_at != null && (epic.status === 'executing' || epic.status === 'prepare_failed');
  const pending = epic.pending_decision_keys;
  const focused = afterApproval && count > 0 && inReview.every((item) => pending.includes(item.key));
  const confirmable = afterApproval && count === 0 && pending.length > 0;
  const invalidates = epic.approved_at != null && count > 0 && !focused;
  // The product conversation is reopened (D6): the server refuses both until the new PRD is confirmed.
  const blocked = epic.product_in_review;

  return (
    <DividedSection $gap={2} aria-label="Aprovação do épico técnico">
      {epic.approved_at && epic.approved_by && (
        <Muted>
          Aprovado por {epic.approved_by} em {new Date(epic.approved_at).toLocaleString('pt-BR')}
        </Muted>
      )}
      {invalidates && !blocked && (
        <Notice $tone="warning" role="status">
          {INVALIDATES_TEXT}
        </Notice>
      )}
      {blocked && (
        <Notice $tone="warning" role="status">
          {BLOCKED_IN_REVIEW_TEXT}
        </Notice>
      )}
      <Row>
        {count > 0 ? (
          <Button type="button" $variant="primary" onClick={() => review.mutate()} disabled={blocked || review.isPending}>
            {focused ? `Ajustar ${count} ${count === 1 ? 'decisão nova' : 'decisões novas'}` : `Enviar ${count} para revisão`}
          </Button>
        ) : confirmable ? (
          <Button type="button" $variant="primary" onClick={() => confirm.mutate()} disabled={blocked || confirm.isPending}>
            Confirmar {pending.length} {pending.length === 1 ? 'novidade' : 'novidades'}
          </Button>
        ) : (
          <Button
            type="button"
            $variant="primary"
            onClick={() => setApproving(true)}
            disabled={blocked || approved || epic.status !== 'planning' || approve.isPending}
          >
            Aprovar épico
          </Button>
        )}
      </Row>
      {stale ? (
        <Notice $tone="warning" role="alert">
          {STALE_TEXT}{' '}
          <Button type="button" $variant="ghost" onClick={reload}>
            <RefreshCw size={12} aria-hidden /> Recarregar
          </Button>
        </Notice>
      ) : (
        error && !approving && <ErrorText role="alert">{technicalError(error)}</ErrorText>
      )}
      {approving && (
        <ApproveDialog
          epic={epic}
          pending={approve.isPending}
          error={approve.error && !stale ? technicalError(approve.error) : null}
          onConfirm={(boardId) => approve.mutate(boardId)}
          onClose={() => setApproving(false)}
        />
      )}
    </DividedSection>
  );
}
