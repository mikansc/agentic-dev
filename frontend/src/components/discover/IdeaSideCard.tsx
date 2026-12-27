import { ExternalLink, FileCheck2, FileText, Play, Trash2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { useLocation } from 'react-router';
import { epicPath, ideaReviewPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { Button, ButtonLink, ConfirmDialog, DescriptionList, ErrorText, Muted, Panel, Row } from '../ui';
import { formatDate } from '../tokens/TokenList';
import { IdeaContextSection } from './IdeaContextSection';
import { START_BLOCK_TEXT, type StartBlock } from './ideaState';
import { IdeaStatusBadge } from './IdeaStatusBadge';

interface Props {
  idea: Idea;
  onClose: () => void;
  closing?: boolean;
  onDiscard: () => Promise<unknown>;
  discarding?: boolean;
  discardError?: string | null;
  /** Receives the idea the backend answered with after the context changed. */
  onIdeaChange: (next: Idea) => void;
  /** Opens the confirmation of **Iniciar refinamento** (an `awaiting` idea only). */
  onStart: () => void;
  /** Why the start is unavailable now, or null when it is available. */
  startBlock?: StartBlock | null;
}

/**
 * Side card of the idea page: status, dates, the context (files) and the actions (close, review the PRD, discard, open the epic).
 * An idea awaiting its refinement can be started or discarded: closing it explains why it is unavailable.
 */
const SideCardPanel = styled(Panel)`
  grid-area: side;
  position: sticky;
  top: 0;
  align-self: start;
  max-height: calc(100dvh - 52px - 40px);
  overflow-y: auto;
`;

const CLOSE_UNAVAILABLE_ID = 'idea-close-unavailable';
const START_UNAVAILABLE_ID = 'idea-start-unavailable';

export function IdeaSideCard({
  idea,
  onClose,
  closing,
  onDiscard,
  discarding,
  discardError,
  onIdeaChange,
  onStart,
  startBlock = null,
}: Props) {
  const location = useLocation();
  const [confirming, setConfirming] = useState(false);
  const refining = idea.status === 'refining';
  const awaiting = idea.status === 'awaiting';
  const idle = !idea.active_turn;
  const canClose = refining && idle && !closing;
  const hasActions = refining || awaiting || (idea.status === 'closed' && Boolean(idea.epic_id));

  // The dialog stays outside the sticky card: sticky creates a stacking context that would trap the overlay.
  return (
    <>
      <SideCardPanel as="aside" aria-label="Detalhes da ideia" $gap={3}>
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
        <IdeaContextSection idea={idea} onIdeaChange={onIdeaChange} />
        {hasActions && (
          <Row $gap={2}>
            {refining && idea.draft && (
              <ButtonLink to={ideaReviewPath(idea.project_id, idea.id)} state={location.state}>
                <FileText size={14} aria-hidden /> Revisar PRD
              </ButtonLink>
            )}
            {idea.epic_id && (
              <ButtonLink to={epicPath(idea.project_id, idea.epic_id)}>
                <ExternalLink size={14} aria-hidden /> Ver épico
              </ButtonLink>
            )}
            {awaiting && (
              <Button
                type="button"
                $variant="primary"
                onClick={onStart}
                disabled={startBlock !== null}
                aria-describedby={startBlock ? START_UNAVAILABLE_ID : undefined}
              >
                <Play size={14} aria-hidden /> Iniciar refinamento
              </Button>
            )}
            {(refining || awaiting) && (
              <Button
                type="button"
                $variant={refining ? 'primary' : undefined}
                onClick={onClose}
                disabled={!canClose}
                title={!idle ? 'Aguarde o agente terminar' : undefined}
                aria-describedby={awaiting ? CLOSE_UNAVAILABLE_ID : undefined}
              >
                <FileCheck2 size={14} aria-hidden /> Fechar ideia
              </Button>
            )}
            {/* A reopened product goes back to its epic by confirming the new PRD, never by discarding. */}
            {(refining || awaiting) && !idea.epic_id && (
              <Button type="button" $variant="danger" onClick={() => setConfirming(true)} disabled={!idle}>
                <Trash2 size={14} aria-hidden /> Descartar
              </Button>
            )}
          </Row>
        )}
        {awaiting && startBlock && (
          <Muted id={START_UNAVAILABLE_ID} data-testid="side-start-unavailable">
            {START_BLOCK_TEXT[startBlock]}
          </Muted>
        )}
        {awaiting && (
          <Muted id={CLOSE_UNAVAILABLE_ID} data-testid="close-unavailable">
            Fechar a ideia só fica disponível depois que o refinamento começa: ainda não há conversa com o agente
            para virar PRD.
          </Muted>
        )}
        {!confirming && discardError && <ErrorText role="alert">{discardError}</ErrorText>}
      </SideCardPanel>
      {confirming && (
        <ConfirmDialog
          title="Descartar ideia?"
          message={
            awaiting
              ? 'A ideia ainda não foi enviada ao agente. Ela fica descartada, disponível somente para leitura, e não é possível retomá-la depois.'
              : 'A ideia sai do refinamento e a conversa fica disponível somente para leitura. Não é possível retomá-la depois.'
          }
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
