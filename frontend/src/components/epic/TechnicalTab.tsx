import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { Button, ConfirmDialog, ErrorText, Markdown, Muted, Panel, Row, SectionHeader, Stack } from '../ui';
import type { Epic, TechDecision, TechRound } from '../../types/api';
import { useApprovalDraft } from '../../hooks/useApprovalDraft';
import { ApprovalBar, canDecide } from './ApprovalBar';
import { ComplementDialog } from './ComplementDialog';
import { DecisionList, canCreateCards } from './DecisionList';
import { PRODUCT_REVIEW_TEXT, ProductReviewNotice } from './ProductReviewNotice';
import { CardFormDialog } from '../kanban/CardFormDialog';
import { cardDraftScope } from '../kanban/cardDraftScope';
import { TechnicalChat, technicalError, useConversationBusy } from './TechnicalChat';

/** The technical chat can restart from an agent reply (RF-13): the epic in planning, its product not in review. */
function canRestart(epic: Epic): boolean {
  return epic.status === 'planning' && !epic.archived_at && !epic.product_in_review;
}

/**
 * "Criar card" on a decision (AD-511): the card form opens over the tab, pre-filled with the epic and the
 * decision, on the epic's target board (or the default one), with a draft scope of its own.
 */
function useCreateCardFromDecision(epic: Epic) {
  const queryClient = useQueryClient();
  const [decision, setDecision] = useState<TechDecision | null>(null);
  // Closes with the shortcut: an epic completed or archived while the form is open no longer takes cards.
  const dialog = decision && canCreateCards(epic) && (
    <CardFormDialog
      projectId={epic.project_id}
      boardId={epic.target_board_id ?? undefined}
      initialEpicId={epic.id}
      initialDescription={`Decisão ${decision.key} — ${decision.current.title}\n\n`}
      draftScope={`${cardDraftScope(epic.project_id, epic.target_board_id ?? undefined)}:decision:${epic.id}:${decision.key}`}
      onSaved={() => void queryClient.invalidateQueries({ queryKey: queryKeys.epic(epic.project_id, epic.id) })}
      onClose={() => setDecision(null)}
    />
  );
  return { open: setDecision, dialog };
}

function useApplyEpic(epic: Epic) {
  const queryClient = useQueryClient();
  return (next: Epic) => queryClient.setQueryData(queryKeys.epic(epic.project_id, epic.id), next);
}

/** No technical conversation yet: start one (needs a runner). Migrated epics show their legacy text above. */
function StartRefinement({ epic }: { epic: Epic }) {
  const start = useMutation({ mutationFn: () => api.startTechnical(epic.project_id, epic.id), onSuccess: useApplyEpic(epic) });
  const planning = epic.status === 'planning' && !epic.archived_at;
  const blocked = epic.product_in_review;
  return (
    <>
      {epic.technical_summary && (
        <Stack as="section" $gap={3} aria-label="Texto técnico anterior">
          <SectionHeader title="Texto técnico anterior" level={3} />
          <Markdown>{epic.technical_summary}</Markdown>
        </Stack>
      )}
      <Stack as="section" $gap={3}>
        <Muted>
          O refinamento técnico é uma conversa com o agente técnico a partir do PRD aprovado. Ao fechar a rodada, ele
          registra o resumo arquitetural e as decisões, cada uma ligada aos requisitos que atende.
        </Muted>
        {planning ? (
          <Row>
            <Button type="button" onClick={() => start.mutate()} disabled={blocked || start.isPending}>
              Iniciar refinamento técnico
            </Button>
          </Row>
        ) : (
          <Muted>O refinamento técnico só começa enquanto o épico está em planejamento.</Muted>
        )}
        {start.error && <ErrorText role="alert">{technicalError(start.error)}</ErrorText>}
      </Stack>
    </>
  );
}

function roundTitle(kind: TechRound['kind'] | undefined): string {
  if (kind === 'review') return 'Rodada de revisão';
  if (kind === 'complement') return 'Rodada complementar';
  return 'Refinamento técnico';
}

/** A round is open: the chat, "Fechar refinamento" and the current decisions read-only. */
function OpenRound({ epic, conversationId }: { epic: Epic; conversationId: string }) {
  const queryClient = useQueryClient();
  const applyEpic = useApplyEpic(epic);
  const busy = useConversationBusy(conversationId);
  const [clearErrorsKey, setClearErrorsKey] = useState(0);
  const close = useMutation({
    mutationFn: () => api.closeTechnical(epic.project_id, epic.id),
    onMutate: () => setClearErrorsKey((k) => k + 1),
    onSuccess: (next) => {
      applyEpic(next);
      void queryClient.invalidateQueries({ queryKey: queryKeys.idea(conversationId) });
    },
  });
  const [cancelling, setCancelling] = useState(false);
  const cancel = useMutation({
    mutationFn: () => api.cancelComplement(epic.project_id, epic.id),
    onSuccess: (next) => {
      applyEpic(next);
      void queryClient.invalidateQueries({ queryKey: queryKeys.idea(conversationId) });
      setCancelling(false);
    },
  });
  const createCard = useCreateCardFromDecision(epic);
  const blocked = epic.product_in_review;
  const complement = epic.open_round?.kind === 'complement';
  return (
    <>
      <Stack as="section" $gap={3} aria-label="Conversa técnica">
        <SectionHeader
          title={roundTitle(epic.open_round?.kind)}
          level={3}
          actions={
            <Row>
              {complement && (
                <Button type="button" $variant="ghost" onClick={() => setCancelling(true)} disabled={blocked}>
                  Cancelar rodada
                </Button>
              )}
              <Button type="button" onClick={() => close.mutate()} disabled={blocked || busy || close.isPending}>
                Fechar refinamento
              </Button>
            </Row>
          }
        />
        {epic.open_round?.kind === 'complement' && epic.open_round.objective && (
          <Muted>
            <strong>Objetivo:</strong> {epic.open_round.objective}
          </Muted>
        )}
        <TechnicalChat
          conversationId={conversationId}
          open
          blockedReason={blocked ? PRODUCT_REVIEW_TEXT : undefined}
          restartable={canRestart(epic)}
          onActionStart={() => close.reset()}
          clearErrorsKey={clearErrorsKey}
        />
        {close.error && <ErrorText role="alert">{technicalError(close.error)}</ErrorText>}
      </Stack>
      {epic.decisions.length > 0 && (
        <Stack as="section" $gap={3} aria-label="Decisões atuais">
          <SectionHeader title="Decisões atuais" level={3} />
          <DecisionList epic={epic} onCreateCard={createCard.open} />
        </Stack>
      )}
      {createCard.dialog}
      {cancelling && (
        <ConfirmDialog
          title="Cancelar rodada complementar"
          message="A rodada é encerrada e arquivada sem gerar versões; as decisões e a aprovação continuam como estão. A conversa dessa rodada não poderá ser retomada."
          confirmLabel="Cancelar rodada"
          danger
          pending={cancel.isPending}
          error={cancel.error ? technicalError(cancel.error) : null}
          onConfirm={() => cancel.mutate()}
          onCancel={() => {
            cancel.reset();
            setCancelling(false);
          }}
        />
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
  const applyEpic = useApplyEpic(epic);
  const [complementing, setComplementing] = useState(false);
  const createCard = useCreateCardFromDecision(epic);
  const canComplement = deciding && epic.decisions.length > 0;
  return (
    <>
      {epic.technical_summary && (
        <Stack as="section" $gap={3} aria-label="Resumo arquitetural">
          <SectionHeader title="Resumo arquitetural" level={3} />
          <Markdown>{epic.technical_summary}</Markdown>
        </Stack>
      )}
      <Stack as="section" $gap={3} aria-label="Decisões">
        <SectionHeader title="Decisões" level={3} />
        {epic.decisions.length > 0 ? (
          <DecisionList
            epic={epic}
            choiceOf={deciding ? draft.choiceOf : undefined}
            onChange={deciding ? draft.update : undefined}
            onCreateCard={createCard.open}
          />
        ) : (
          <Muted>Nenhuma decisão registrada.</Muted>
        )}
        {deciding && epic.decisions.length > 0 && (
          <ApprovalBar epic={epic} inReview={draft.inReview} onSent={draft.clear} />
        )}
      </Stack>
      <Stack as="section" $gap={3}>
        <Row>
          {canComplement && (
            <Button type="button" onClick={() => setComplementing(true)} disabled={epic.product_in_review}>
              Nova rodada complementar
            </Button>
          )}
          <Button type="button" $variant="ghost" onClick={() => setShowChat((v) => !v)} aria-expanded={showChat}>
            {showChat ? 'Ocultar conversa' : 'Ver conversa'}
          </Button>
        </Row>
        {showChat && (
          <TechnicalChat
            conversationId={conversationId}
            open={false}
            restartable={canRestart(epic)}
          />
        )}
      </Stack>
      {createCard.dialog}
      {complementing && (
        <ComplementDialog epic={epic} onClose={() => setComplementing(false)} onOpened={applyEpic} />
      )}
    </>
  );
}

/** The technical epic (feature 029): a refinement chat producing a summary and decisions tied to the PRD.
 * While the product is in review (D6), its actions are disabled and the notice says why. */
export function TechnicalTab({ epic }: { epic: Epic }) {
  const conversationId = epic.technical_conversation_id;
  return (
    <Panel $gap={5}>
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
