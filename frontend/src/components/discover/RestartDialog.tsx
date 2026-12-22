import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { History } from 'lucide-react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { Idea } from '../../types/api';
import { ConfirmDialog, Muted, Stack, Text } from '../ui';

export function archivedText(count: number): string {
  return count === 1 ? '1 mensagem será arquivada' : `${count} mensagens serão arquivadas`;
}

/** What a technical restart reverts (D9): the rounds closed since the reply's round began and their decisions. */
export function revertedText(rounds: number[], decisions: string[]): string {
  const roundsText = rounds.length === 1 ? `A rodada ${rounds[0]} é revertida` : `As rodadas ${rounds.join(', ')} são revertidas`;
  const decisionsText =
    decisions.length === 0
      ? 'nenhuma decisão muda'
      : decisions.length === 1
        ? `a decisão ${decisions[0]} volta ao estado anterior`
        : `${decisions.length} decisões voltam ao estado anterior (${decisions.join(', ')})`;
  return `${roundsText} e ${decisionsText}.`;
}

/** Confirms a restart from an agent reply with the exact impact from the server (recomeçar conversas, D5/D11).
 * Errors, including "no runner online", are shown as the server sends them. */
export function RestartDialog({
  ideaId,
  messageId,
  onStart,
  onClose,
}: {
  ideaId: string;
  messageId: string;
  onStart?: () => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const preview = useQuery({
    queryKey: queryKeys.restartPreview(ideaId, messageId),
    queryFn: () => api.restartPreview(ideaId, messageId),
    gcTime: 0,
    retry: false,
  });
  const restart = useMutation({
    mutationFn: () => api.restartIdea(ideaId, messageId),
    onMutate: () => {
      onStart?.();
    },
    onSuccess: (idea: Idea) => {
      queryClient.setQueryData(queryKeys.idea(idea.id), idea);
      void queryClient.invalidateQueries({ queryKey: queryKeys.idea(idea.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(idea.project_id) });
      // A reopened product changes its epic (EPIC_UPDATED also refreshes it).
      if (idea.epic_id) void queryClient.invalidateQueries({ queryKey: queryKeys.epic(idea.project_id, idea.epic_id) });
      onClose();
    },
  });
  const impact = preview.data;
  const error = preview.error ?? restart.error;

  return (
    <ConfirmDialog
      title="Recomeçar daqui"
      message="Esta resposta e tudo o que veio depois saem da conversa e ficam arquivados. O agente responde de novo à mensagem anterior."
      confirmLabel="Recomeçar"
      confirmIcon={<History size={14} aria-hidden />}
      pending={!impact || restart.isPending}
      error={error ? errorMessage(error) : null}
      onConfirm={() => restart.mutate()}
      onCancel={onClose}
    >
      {preview.isLoading && <Muted>Calculando o impacto…</Muted>}
      {impact && (
        <Stack $gap={1} data-testid="restart-impact">
          <strong>{archivedText(impact.messages_count)}.</strong>
          {impact.draft_discarded && (
            <Text as="p" data-testid="restart-draft-warning">
              O rascunho do PRD gerado nesta parte da conversa será descartado.
            </Text>
          )}
          {impact.rounds_reverted.length > 0 && (
            <Text as="p" data-testid="restart-reverts-warning">
              {revertedText(impact.rounds_reverted, impact.decisions_reverted)} A rodada da resposta volta a ficar
              aberta, as decisões criadas depois deixam de valer e a aprovação técnica é retirada.
            </Text>
          )}
          {impact.reopens_product && (
            <Text as="p" data-testid="restart-reopens-warning">
              A ideia volta para refinamento e o épico fica com o produto em revisão: o refinamento técnico e a
              aprovação ficam bloqueados até você confirmar o PRD novo. O PRD aprovado continua no épico até lá.
            </Text>
          )}
        </Stack>
      )}
    </ConfirmDialog>
  );
}
