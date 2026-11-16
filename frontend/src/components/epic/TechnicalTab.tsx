import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { useRunnerOnline } from '../../hooks/useRunnerOnline';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { Epic } from '../../types/api';
import { Markdown } from '../common/Markdown';
import { Notice } from '../discover/DiscoverNotices';
import { BLOCK_RUNNER } from '../discover/ideaState';
import { useApprovalDraft } from '../../hooks/useApprovalDraft';
import { ApprovalBar, canDecide } from './ApprovalBar';
import { DecisionList } from './DecisionList';
import { PRODUCT_REVIEW_TEXT, ProductReviewNotice } from './ProductReviewNotice';
import { TechnicalChat, technicalError, useConversationBusy } from './TechnicalChat';

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  h3 { margin: 0; font-size: 15px; }
`;

/** The technical chat can restart from an agent reply (RF-13): the epic in planning, its product not in review. */
function canRestart(epic: Epic): boolean {
  return epic.status === 'planning' && !epic.archived_at && !epic.product_in_review;
}

function useApplyEpic(epic: Epic) {
  const queryClient = useQueryClient();
  return (next: Epic) => queryClient.setQueryData(queryKeys.epic(epic.project_id, epic.id), next);
}

/** No technical conversation yet: start one (needs a runner). Migrated epics show their legacy text above. */
function StartRefinement({ epic }: { epic: Epic }) {
  const online = useRunnerOnline(epic.project_id);
  const start = useMutation({ mutationFn: () => api.startTechnical(epic.project_id, epic.id), onSuccess: useApplyEpic(epic) });
  const planning = epic.status === 'planning' && !epic.archived_at;
  const blocked = epic.product_in_review;
  return (
    <>
      {epic.technical_summary && (
        <Section aria-label="Texto técnico anterior">
          <h3>Texto técnico anterior</h3>
          <Markdown>{epic.technical_summary}</Markdown>
        </Section>
      )}
      <Section>
        <Muted>
          O refinamento técnico é uma conversa com o agente técnico a partir do PRD aprovado. Ao fechar a rodada, ele
          registra o resumo arquitetural e as decisões, cada uma ligada aos requisitos que atende.
        </Muted>
        {planning ? (
          <Row>
            <Button type="button" onClick={() => start.mutate()} disabled={blocked || !online || start.isPending}>
              Iniciar refinamento técnico
            </Button>
          </Row>
        ) : (
          <Muted>O refinamento técnico só começa enquanto o épico está em planejamento.</Muted>
        )}
        {planning && !online && <Notice role="status">{BLOCK_RUNNER}</Notice>}
        {start.error && <ErrorText role="alert">{technicalError(start.error)}</ErrorText>}
      </Section>
    </>
  );
}

/** A round is open: the chat, "Fechar refinamento" and the current decisions read-only. */
function OpenRound({ epic, conversationId }: { epic: Epic; conversationId: string }) {
  const online = useRunnerOnline(epic.project_id);
  const busy = useConversationBusy(conversationId);
  const close = useMutation({ mutationFn: () => api.closeTechnical(epic.project_id, epic.id), onSuccess: useApplyEpic(epic) });
  const blocked = epic.product_in_review;
  return (
    <>
      <Section aria-label="Conversa técnica">
        <Row $justify="space-between">
          <h3>{epic.open_round?.kind === 'review' ? 'Rodada de revisão' : 'Refinamento técnico'}</h3>
          <Button type="button" onClick={() => close.mutate()} disabled={blocked || !online || busy || close.isPending}>
            Fechar refinamento
          </Button>
        </Row>
        <TechnicalChat
          projectId={epic.project_id}
          conversationId={conversationId}
          open
          blockedReason={blocked ? PRODUCT_REVIEW_TEXT : undefined}
          restartable={canRestart(epic)}
        />
        {close.error && <ErrorText role="alert">{technicalError(close.error)}</ErrorText>}
      </Section>
      {epic.decisions.length > 0 && (
        <Section aria-label="Decisões atuais">
          <h3>Decisões atuais</h3>
          <DecisionList epic={epic} />
        </Section>
      )}
    </>
  );
}

/**
 * No round open: the summary and decisions, each Aprovado or Revisar, and the approval bar; the
 * conversation's history on demand.
 */
function Refined({ epic, conversationId }: { epic: Epic; conversationId: string }) {
  const [showChat, setShowChat] = useState(false);
  const draft = useApprovalDraft(epic.id, epic.technical_revision);
  const deciding = canDecide(epic);
  return (
    <>
      {epic.technical_summary && (
        <Section aria-label="Resumo arquitetural">
          <h3>Resumo arquitetural</h3>
          <Markdown>{epic.technical_summary}</Markdown>
        </Section>
      )}
      <Section aria-label="Decisões">
        <h3>Decisões</h3>
        {epic.decisions.length > 0 ? (
          <DecisionList
            epic={epic}
            choiceOf={deciding ? draft.choiceOf : undefined}
            onChange={deciding ? draft.update : undefined}
          />
        ) : (
          <Muted>Nenhuma decisão registrada.</Muted>
        )}
        {deciding && epic.decisions.length > 0 && (
          <ApprovalBar epic={epic} inReview={draft.inReview} onSent={draft.clear} />
        )}
      </Section>
      <Section>
        <Row>
          <Button type="button" $variant="ghost" onClick={() => setShowChat((v) => !v)} aria-expanded={showChat}>
            {showChat ? 'Ocultar conversa' : 'Ver conversa'}
          </Button>
        </Row>
        {showChat && (
          <TechnicalChat
            projectId={epic.project_id}
            conversationId={conversationId}
            open={false}
            restartable={canRestart(epic)}
          />
        )}
      </Section>
    </>
  );
}

/** The technical epic (feature 029): a refinement chat producing a summary and decisions tied to the PRD.
 * While the product is in review (D6), its actions are disabled and the notice says why. */
export function TechnicalTab({ epic }: { epic: Epic }) {
  const conversationId = epic.technical_conversation_id;
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {epic.product_in_review && !epic.archived_at && <ProductReviewNotice epic={epic} />}
      {!conversationId ? (
        <StartRefinement epic={epic} />
      ) : epic.open_round ? (
        <OpenRound epic={epic} conversationId={conversationId} />
      ) : (
        <Refined epic={epic} conversationId={conversationId} />
      )}
    </Panel>
  );
}
