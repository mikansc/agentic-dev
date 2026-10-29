import { ArrowLeft, ExternalLink, FileCheck2, FileText, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { deliveryPath, ideaReviewPath, projectPath } from '../../routes/paths';
import { Button, ErrorText, Row } from '../../styles/ui';
import type { Idea } from '../../types/api';
import { ConfirmDialog } from '../common/ConfirmDialog';
import { IdeaStatusBadge } from './IdeaStatusBadge';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 6px;
  h2 { margin: 0; font-size: 18px; overflow-wrap: anywhere; }
`;

const LinkButton = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  font-size: 13px;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
`;

const Back = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
`;

interface Props {
  idea: Idea;
  runnerOnline: boolean;
  onClose: () => void;
  closing?: boolean;
  onDiscard: () => Promise<unknown>;
  discarding?: boolean;
  discardError?: string | null;
}

/** Title, status and the idea's actions: close (generate the PRD), review the PRD, discard, open the delivery. */
export function IdeaHeader({ idea, runnerOnline, onClose, closing, onDiscard, discarding, discardError }: Props) {
  const [confirming, setConfirming] = useState(false);
  const refining = idea.status === 'refining';
  const idle = !idea.active_turn;
  const canClose = refining && idle && runnerOnline && !closing;

  return (
    <Header>
      <Back to={projectPath(idea.project_id, 'discover')}>
        <ArrowLeft size={12} aria-hidden /> Ideias
      </Back>
      <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, flex: 1 }}>
          <h2>{idea.title}</h2>
          <IdeaStatusBadge status={idea.status} />
        </div>
        <Row>
          {refining && idea.draft && (
            <LinkButton to={ideaReviewPath(idea.project_id, idea.id)}>
              <FileText size={14} aria-hidden /> Revisar PRD
            </LinkButton>
          )}
          {idea.status === 'closed' && idea.delivery_id && (
            <LinkButton to={deliveryPath(idea.project_id, idea.delivery_id)}>
              <ExternalLink size={14} aria-hidden /> Ver Entrega
            </LinkButton>
          )}
          {refining && (
            <>
              <Button
                type="button"
                $variant="primary"
                onClick={onClose}
                disabled={!canClose}
                title={!runnerOnline ? 'Runner offline' : !idle ? 'Aguarde o agente terminar' : undefined}
              >
                <FileCheck2 size={14} aria-hidden /> Fechar ideia
              </Button>
              <Button type="button" $variant="danger" onClick={() => setConfirming(true)} disabled={!idle}>
                <Trash2 size={14} aria-hidden /> Descartar
              </Button>
            </>
          )}
        </Row>
      </Row>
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
      {!confirming && discardError && <ErrorText role="alert">{discardError}</ErrorText>}
    </Header>
  );
}
