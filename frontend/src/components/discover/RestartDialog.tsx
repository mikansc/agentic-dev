import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { History } from 'lucide-react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { Idea } from '../../types/api';
import { Modal } from '../layout/Modal';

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
  onClose,
}: {
  ideaId: string;
  messageId: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const preview = useQuery({
    queryKey: ['restartPreview', ideaId, messageId],
    queryFn: () => api.restartPreview(ideaId, messageId),
    gcTime: 0,
    retry: false,
  });
  const restart = useMutation({
    mutationFn: () => api.restartIdea(ideaId, messageId),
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

  return (
    <Modal title="Recomeçar daqui" onClose={onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Muted>
          Esta resposta e tudo o que veio depois saem da conversa e ficam arquivados. O agente responde de novo à
          mensagem anterior.
        </Muted>
        {preview.isLoading && <Muted>Calculando o impacto…</Muted>}
        {impact && (
          <div data-testid="restart-impact">
            <strong>{archivedText(impact.messages_count)}.</strong>
            {impact.draft_discarded && (
              <p style={{ margin: '6px 0 0' }} data-testid="restart-draft-warning">
                O rascunho do PRD gerado nesta parte da conversa será descartado.
              </p>
            )}
            {impact.rounds_reverted.length > 0 && (
              <p style={{ margin: '6px 0 0' }} data-testid="restart-reverts-warning">
                {revertedText(impact.rounds_reverted, impact.decisions_reverted)} A rodada da resposta volta a ficar
                aberta, as decisões criadas depois deixam de valer e a aprovação técnica é retirada.
              </p>
            )}
            {impact.reopens_product && (
              <p style={{ margin: '6px 0 0' }} data-testid="restart-reopens-warning">
                A ideia volta para refinamento e o épico fica com o produto em revisão: o refinamento técnico e a
                aprovação ficam bloqueados até você confirmar o PRD novo. O PRD aprovado continua no épico até lá.
              </p>
            )}
          </div>
        )}
        {preview.error && <ErrorText role="alert">{errorMessage(preview.error)}</ErrorText>}
        {restart.error && <ErrorText role="alert">{errorMessage(restart.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button
            $variant="primary"
            type="button"
            onClick={() => restart.mutate()}
            disabled={!impact || restart.isPending}
          >
            <History size={14} /> Recomeçar
          </Button>
        </Row>
      </div>
    </Modal>
  );
}
