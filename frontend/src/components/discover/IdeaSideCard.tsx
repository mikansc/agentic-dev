import { ExternalLink, FileCheck2, FileText, Trash2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { epicPath, ideaReviewPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { Button, ButtonLink, ConfirmDialog, DescriptionList, ErrorText } from '../ui';
import { formatDate } from '../tokens/TokenList';
import { IdeaStatusBadge } from './IdeaStatusBadge';

const Card = styled.aside`
  grid-area: side;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  padding: ${({ theme }) => theme.space(4)};
  position: sticky;
  top: 0;
  align-self: start;
  max-height: calc(100dvh - 52px - ${({ theme }) => theme.space(10)});
  overflow-y: auto;

  @media (max-width: 900px) {
    position: static;
    max-height: none;
    overflow-y: visible;
  }
`;

const Actions = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(2)};
`;

interface Props {
  idea: Idea;
  onClose: () => void;
  closing?: boolean;
  onDiscard: () => Promise<unknown>;
  discarding?: boolean;
  discardError?: string | null;
}

/** Side card of the idea page: status, dates and the actions (close, review the PRD, discard, open the epic). */
export function IdeaSideCard({ idea, onClose, closing, onDiscard, discarding, discardError }: Props) {
  const [confirming, setConfirming] = useState(false);
  const refining = idea.status === 'refining';
  const idle = !idea.active_turn;
  const canClose = refining && idle && !closing;
  const hasActions = refining || (idea.status === 'closed' && Boolean(idea.epic_id));

  // The dialog stays outside the sticky card: sticky creates a stacking context that would trap the overlay.
  return (
    <>
      <Card aria-label="Detalhes da ideia">
        <IdeaStatusBadge status={idea.status} />
        <DescriptionList>
          <dt>Criada em</dt>
          <dd>
            <time dateTime={idea.created_at}>{formatDate(idea.created_at)}</time>
          </dd>
          <dt>Atualizada em</dt>
          <dd>
            <time dateTime={idea.updated_at}>{formatDate(idea.updated_at)}</time>
          </dd>
        </DescriptionList>
        {hasActions && (
          <Actions>
            {refining && idea.draft && (
              <ButtonLink to={ideaReviewPath(idea.project_id, idea.id)}>
                <FileText size={14} aria-hidden /> Revisar PRD
              </ButtonLink>
            )}
            {idea.epic_id && (
              <ButtonLink to={epicPath(idea.project_id, idea.epic_id)}>
                <ExternalLink size={14} aria-hidden /> Ver épico
              </ButtonLink>
            )}
            {refining && (
              <>
                <Button
                  type="button"
                  $variant="primary"
                  onClick={onClose}
                  disabled={!canClose}
                  title={!idle ? 'Aguarde o agente terminar' : undefined}
                >
                  <FileCheck2 size={14} aria-hidden /> Fechar ideia
                </Button>
                {/* A reopened product goes back to its epic by confirming the new PRD, never by discarding. */}
                {!idea.epic_id && (
                  <Button type="button" $variant="danger" onClick={() => setConfirming(true)} disabled={!idle}>
                    <Trash2 size={14} aria-hidden /> Descartar
                  </Button>
                )}
              </>
            )}
          </Actions>
        )}
        {!confirming && discardError && <ErrorText role="alert">{discardError}</ErrorText>}
      </Card>
      {confirming && (
        <ConfirmDialog
          title="Descartar ideia?"
          message="A ideia sai do refinamento e a conversa fica disponível somente para leitura. Não é possível retomá-la depois."
          confirmLabel="Descartar ideia"
          danger
          pending={discarding}
          error={discardError}
          onCancel={() => setConfirming(false)}
          onConfirm={() =>
            void onDiscard().then(
              () => setConfirming(false),
              () => undefined,
            )
          }
        />
      )}
    </>
  );
}
