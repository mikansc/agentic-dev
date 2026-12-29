import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router';
import styled from 'styled-components';
import { ChatInput } from '../components/discover/ChatInput';
import { ChatThread } from '../components/discover/ChatThread';
import { AgentMissingNotice, isAgentMissing, useDiscoverAgentMissing } from '../components/discover/DiscoverNotices';
import { IdeaAwaitingPanel, IdeaEditLostNotice } from '../components/discover/IdeaAwaitingPanel';
import { IdeaHeader } from '../components/discover/IdeaHeader';
import { IdeaSideCard } from '../components/discover/IdeaSideCard';
import {
  answersByQuestion,
  chatBlockReason,
  latestPrdStatus,
  pendingQuestions,
  retryableError,
  retryableMessage,
  type StartBlock,
} from '../components/discover/ideaState';
import { MessageBubble } from '../components/discover/MessageBubble';
import { mapFallbacksToAnchorMessages } from '../components/runs/FallbackPresentation';
import { RestartDialog } from '../components/discover/RestartDialog';
import { StartRefinementDialog } from '../components/discover/StartRefinementDialog';
import { ThinkingIndicator } from '../components/discover/ThinkingIndicator';
import { useIdeaTextEdit } from '../components/discover/useIdeaTextEdit';
import { useIdeaTitleEdit } from '../components/discover/useIdeaTitleEdit';
import { useProjectContext } from '../components/layout/ProjectContext';
import { EmptyState, ErrorText, LoadingState, Notice, SmartLink, Stack } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { discoverBackPath, epicPath, ideaReviewPath, SECTION_LABELS } from '../routes/paths';
import { api, errorCode, errorMessage } from '../services/api';
import { dispatchErrorMessage } from '../components/projects/repositoryErrors';
import { down } from '../styles/theme';
import type { DiscoverAnswer, Epic, Idea } from '../types/api';

// The card comes first in the DOM; only the grid areas change at the breakpoint, so the chat never remounts.
const Layout = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  grid-template-areas: 'chat side';
  gap: ${({ theme }) => theme.space(4)};
  align-items: start;

  ${down('lg')} {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: 'side' 'chat';
  }
`;

const ChatColumn = styled(Stack).attrs({ $gap: 4 })`
  grid-area: chat;
  min-width: 0;
`;

const CONFLICT_TEXT: Record<string, string> = {
  turn_in_progress: 'O agente ainda está respondendo. Aguarde o fim do turno.',
  questions_pending: 'Responda às perguntas acima antes de escrever.',
  runner_offline: 'Runner offline: conecte um runner ao projeto para continuar.',
  idea_not_refining: 'Esta ideia não está mais em refinamento.',
  idea_not_started: 'Inicie o refinamento para conversar com o agente.',
  idea_already_started: 'O refinamento já começou: o texto da ideia não pode mais ser editado.',
  idea_changed: 'A ideia foi alterada por outra pessoa: confira o texto atual e salve de novo.',
  not_retryable: 'Só a última mensagem ou o último turno que falhou pode ser tentado novamente.',
  turn_not_running: 'O turno já terminou.',
  answers_invalid: 'Respostas inválidas: responda todas as perguntas.',
};

/** What each refusal of the start means for the person confirming: the idea stays awaiting, nothing changed. */
const START_REFUSALS: Record<string, string> = {
  discover_agent_missing:
    'Nenhum agente de Discover configurado: configure um agente nos pipelines do projeto. A ideia continua aguardando, sem nenhuma alteração.',
  runner_offline:
    'Runner offline: conecte um Runner ao projeto para iniciar o refinamento. A ideia continua aguardando, sem nenhuma alteração.',
  runner_outdated:
    'O Runner está desatualizado: atualize o Local Runner para a versão mais recente para iniciar o refinamento. A ideia continua aguardando, sem nenhuma alteração.',
  idea_changed:
    'A ideia foi alterada por outra pessoa e não foi possível atualizar o resumo. Feche esta confirmação e abra de novo.',
};

/** Codes that say the idea left `awaiting` while the confirmation was open: nobody can start it any more. */
const START_SUPERSEDED = ['idea_already_started', 'idea_not_refining'];

function startRefusal(error: unknown): string {
  const code = errorCode(error);
  return (code && START_REFUSALS[code]) || dispatchErrorMessage(error);
}

function actionError(error: unknown): string {
  const code = errorCode(error);
  return (code && CONFLICT_TEXT[code]) || dispatchErrorMessage(error);
}

/** A closed idea's product can be reopened from an agent reply only while its epic is active, in planning and
 * not already in review (recomeçar conversas, D7/D11); the server checks it again. */
function canReopen(epic: Epic | undefined): boolean {
  return Boolean(epic && epic.status === 'planning' && !epic.archived_at && !epic.product_in_review);
}

/** The conversation with the discover agent; "thinking" comes only from `idea.active_turn`. */
export function IdeaChatPage() {
  const location = useLocation();
  const { project } = useProjectContext();
  const { ideaId = '' } = useParams();
  const queryClient = useQueryClient();
  const agentMissing = useDiscoverAgentMissing(project.id);
  const idea = useQuery({ queryKey: queryKeys.idea(ideaId), queryFn: () => api.getIdea(ideaId) });
  const turnFallbacks = useQuery({
    queryKey: queryKeys.ideaTurnFallbacks(ideaId),
    queryFn: () => api.getIdeaTurnFallbacks(ideaId),
    enabled: Boolean(ideaId) && Boolean(idea.data) && idea.data?.status !== 'awaiting',
  });
  const fallbackByMessageId = useMemo(
    () => (idea.data ? mapFallbacksToAnchorMessages(idea.data.messages, turnFallbacks.data) : new Map()),
    [idea.data, turnFallbacks.data],
  );
  useDocumentTitle(idea.data?.title, SECTION_LABELS.discover, project.name);
  // The epic a closed idea was confirmed into: restarting it reopens the product (D7).
  const epicId = idea.data?.status === 'closed' ? idea.data.epic_id : null;
  const epic = useQuery({
    queryKey: queryKeys.epic(project.id, epicId ?? ''),
    queryFn: () => api.getEpic(project.id, epicId!),
    enabled: Boolean(epicId),
  });

  const apply = (next: Idea) => {
    queryClient.setQueryData(queryKeys.idea(next.id), next);
    void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(project.id) });
  };
  const send = useMutation({
    mutationFn: (text: string) => api.sendIdeaMessage(ideaId, text),
    onMutate: () => clearErrors('send'),
    onSuccess: apply,
  });
  const answer = useMutation({
    mutationFn: ({ messageId, answers }: { messageId: string; answers: DiscoverAnswer[] }) =>
      api.answerIdeaQuestions(ideaId, messageId, answers),
    onMutate: () => clearErrors('answer'),
    onSuccess: apply,
  });
  const retry = useMutation({
    mutationFn: (messageId: string) => api.retryIdeaMessage(ideaId, messageId),
    onMutate: () => clearErrors('retry'),
    onSuccess: apply,
  });
  const retryTurn = useMutation({
    mutationFn: (turnId: string) => api.retryIdeaTurn(ideaId, turnId),
    onMutate: () => clearErrors('retryTurn'),
    onSuccess: apply,
  });
  const cancel = useMutation({
    mutationFn: (turnId: string) => api.cancelIdeaTurn(ideaId, turnId),
    onMutate: () => clearErrors('cancel'),
    onSuccess: apply,
  });
  const close = useMutation({
    mutationFn: () => api.closeIdea(ideaId),
    onMutate: () => clearErrors('close'),
    onSuccess: apply,
  });
  const discard = useMutation({ mutationFn: () => api.discardIdea(ideaId), onSuccess: apply });
  // **Iniciar refinamento**: the confirmation, the summary refreshed after `idea_changed`, and what to tell the
  // person when the idea left `awaiting` without them (someone started it, or discarded it).
  const [confirmingStart, setConfirmingStart] = useState(false);
  const [startChanged, setStartChanged] = useState(false);
  const [startNotice, setStartNotice] = useState<'started' | 'discarded' | null>(null);
  // This page sent the start: its own DISCOVER_UPDATED can reach the cache before the answer does.
  const startedHere = useRef(false);
  const start = useMutation({
    mutationFn: (revision: number) => api.startIdeaRefinement(ideaId, revision),
    onMutate: () => {
      startedHere.current = true;
      setStartChanged(false);
    },
    onSuccess: (next) => {
      apply(next);
      setConfirmingStart(false);
    },
    onError: async (error) => {
      const code = errorCode(error);
      // Refused, so nothing started from here: whoever starts it next (another person, while the dialog stays open
      // on the new summary or after cancelling) must get the notice. Confirming again goes through onMutate.
      startedHere.current = false;
      if (code === 'idea_changed') {
        // The summary the person confirmed is stale: read the idea again and keep the dialog open on the new one.
        try {
          apply(await api.getIdea(ideaId));
          setStartChanged(true);
        } catch {
          // The refusal text asks to reopen the confirmation.
        }
      } else if (code && START_SUPERSEDED.includes(code)) {
        setConfirmingStart(false);
        setStartNotice(code === 'idea_already_started' ? 'started' : 'discarded');
        void queryClient.invalidateQueries({ queryKey: queryKeys.idea(ideaId) });
      } else if (code === 'discover_agent_missing') {
        void queryClient.invalidateQueries({ queryKey: queryKeys.pipeline(project.id) });
      }
    },
  });
  const edit = useIdeaTextEdit(ideaId, idea.data, apply);
  const titleEdit = useIdeaTitleEdit(ideaId, idea.data, apply);
  const clearErrors = (active?: 'send' | 'answer' | 'retry' | 'retryTurn' | 'cancel' | 'close') => {
    const mutations = { send, answer, retry, retryTurn, cancel, close };
    for (const [key, mutation] of Object.entries(mutations)) {
      if (key !== active) mutation.reset();
    }
  };
  // The agent reply the restart dialog is open for.
  const [restartFrom, setRestartFrom] = useState<string | null>(null);

  // "PRD gerado" banner: only when the generation finishes while this page is open (no auto navigation).
  const prdStatus = idea.data ? latestPrdStatus(idea.data) : null;
  const previous = useRef(prdStatus);
  const [prdReady, setPrdReady] = useState(false);
  useEffect(() => {
    if (previous.current === 'generating' && prdStatus === 'ready') setPrdReady(true);
    if (prdStatus !== 'ready') setPrdReady(false);
    previous.current = prdStatus;
  }, [prdStatus]);

  const stage = idea.data?.status;
  const previousStage = useRef(stage);
  const leftAwaiting = useEffectEvent((next: Idea['status']) => {
    if (next === 'discarded') {
      if (confirmingStart) setStartNotice('discarded');
    } else if (!startedHere.current) {
      setStartNotice('started');
    }
    setConfirmingStart(false);
  });
  useEffect(() => {
    const was = previousStage.current;
    previousStage.current = stage;
    if (was === 'awaiting' && stage && stage !== 'awaiting') leftAwaiting(stage);
  }, [stage]);

  if (idea.isLoading) return <LoadingState label="Carregando ideia…" />;
  if (isAxiosError(idea.error) && idea.error.response?.status === 404) {
    return (
      <EmptyState
        title="Ideia não encontrada"
        description="Esta ideia não existe mais ou o endereço está incorreto."
        action={<SmartLink to={discoverBackPath(project.id, location.state)}>Voltar às ideias</SmartLink>}
      />
    );
  }
  if (idea.error || !idea.data) return <ErrorText role="alert">{errorMessage(idea.error)}</ErrorText>;

  const current = idea.data;
  const refining = current.status === 'refining';
  const awaiting = current.status === 'awaiting';
  // An idea discarded while awaiting never reached the agent: its registered text is all there is to read.
  const neverStarted = awaiting || (current.started_at === null && current.messages.length === 0);
  const turn = current.active_turn;
  const pending = pendingQuestions(current);
  // The idea's own text is the first user text message, when it is the seed (the backend seeds it when the refinement
  // starts). Without a seed (older ideas) the first typed reply is plain text, not the idea.
  const firstUserText = current.messages
    .filter((m) => m.author === 'user' && m.kind === 'text')
    .sort((a, b) => a.seq - b.seq)[0];
  const initialMessageId =
    firstUserText && firstUserText.body?.trim() === current.initial_text.trim() ? firstUserText.id : undefined;
  const retryable = retryableMessage(current);
  const retryableErr = retryableError(current);
  const answers = answersByQuestion(current);
  const restartable = !turn && (refining || (current.status === 'closed' && canReopen(epic.data)));
  const reviewHref = ideaReviewPath(project.id, current.id);
  const lastError = [send, answer, retry, retryTurn, cancel, close].find((m) => m.error)?.error;
  const missing = agentMissing || [send, answer, retry, retryTurn, close].some((m) => isAgentMissing(m.error));
  const blockedReason =
    chatBlockReason(current) ?? (missing ? <AgentMissingNotice projectId={project.id} /> : null);
  // The start waits for the agent, and for the open edit to be saved or cancelled (the confirmation shows the stored text).
  // A `discover_agent_missing` refusal stays in the dialog: the buttons follow the pipeline, re-read after it.
  const startBlock: StartBlock | null = missing ? 'agent' : edit.editing ? 'editing' : null;
  const startError =
    start.error && !(errorCode(start.error) === 'idea_changed' && startChanged) ? startRefusal(start.error) : null;
  const openStart = () => {
    start.reset();
    setStartChanged(false);
    setConfirmingStart(true);
  };

  return (
    <Stack $gap={4}>
      <IdeaHeader idea={current} edit={titleEdit} />
      <Layout>
        <IdeaSideCard
          idea={current}
          onClose={() => close.mutate()}
          closing={close.isPending}
          onDiscard={() => discard.mutateAsync()}
          discarding={discard.isPending}
          discardError={discard.error ? actionError(discard.error) : null}
          onIdeaChange={apply}
          onStart={openStart}
          startBlock={startBlock}
        />
        <ChatColumn>
          {prdReady && current.draft && refining && (
            <Notice $tone="success" role="status" action={
                <Link to={reviewHref} state={location.state}>
                  Revisar PRD
                </Link>
              }>
              PRD gerado.
            </Notice>
          )}
          <IdeaEditLostNotice idea={current} edit={edit} />
          {startNotice && (
            <Notice
              $tone="warning"
              role="status"
              data-testid="start-notice"
              onDismiss={() => setStartNotice(null)}
              dismissLabel="Dispensar aviso"
            >
              {startNotice === 'started'
                ? 'Outra pessoa iniciou o refinamento desta ideia. Ela agora é só para consulta: o texto e o contexto não podem mais ser alterados.'
                : 'Esta ideia foi descartada por outra pessoa antes de iniciar o refinamento. Ela agora é só para consulta.'}
            </Notice>
          )}
          {neverStarted && (
            <IdeaAwaitingPanel
              idea={current}
              edit={edit}
              error={edit.error ? actionError(edit.error) : null}
              onStart={openStart}
              startBlock={startBlock}
            />
          )}
          {!neverStarted && (
            <ChatThread
              messages={current.messages}
              renderMessage={(m) => {
                const fb = fallbackByMessageId.get(m.id);
                return (
                  <MessageBubble
                    message={m}
                    markdownBody={m.id === initialMessageId}
                    answers={answers.get(m.id)}
                    canRetry={refining && !turn && retryable?.id === m.id}
                    onRetry={() => retry.mutate(m.id)}
                    retrying={retry.isPending}
                    canRetryTurn={refining && !turn && retryableErr?.id === m.id}
                    onRetryTurn={() => m.turn_id && retryTurn.mutate(m.turn_id)}
                    retryingTurn={retryTurn.isPending}
                    onRestart={restartable ? () => setRestartFrom(m.id) : undefined}
                    onAnswer={
                      refining && pending?.id === m.id ? (a) => answer.mutate({ messageId: m.id, answers: a }) : undefined
                    }
                    answerDisabled={Boolean(turn) || answer.isPending || missing}
                    reviewHref={refining && current.draft ? reviewHref : undefined}
                    reviewState={location.state}
                    fallback={fb}
                    fallbackLogs={
                      fb
                        ? {
                            queryKey: queryKeys.ideaTurnFallbackLogs(current.id, fb.turn_id),
                            load: () => api.getIdeaTurnFallbackLogs(current.id, fb.turn_id),
                          }
                        : undefined
                    }
                  />
                );
              }}
            >
              {turn && (
                <ThinkingIndicator
                  ideaId={current.id}
                  turn={turn}
                  onCancel={() => cancel.mutate(turn.id)}
                  cancelling={cancel.isPending}
                />
              )}
            </ChatThread>
          )}
          {lastError && !isAgentMissing(lastError) && <ErrorText role="alert">{actionError(lastError)}</ErrorText>}
          {refining || awaiting ? (
            <ChatInput onSend={(text) => send.mutateAsync(text)} blockedReason={blockedReason} pending={send.isPending} />
          ) : (
            <Notice $tone="neutral" role="status" data-testid="read-only-banner">
              {current.status === 'closed'
                ? 'Ideia fechada: a conversa fica disponível somente para leitura.'
                : 'Ideia descartada: a conversa fica disponível somente para leitura.'}
              {current.epic_id && (
                <>
                  {' '}
                  <Link to={epicPath(project.id, current.epic_id)}>Ver épico</Link>
                </>
              )}
            </Notice>
          )}
        </ChatColumn>
      </Layout>
      {confirmingStart && awaiting && (
        <StartRefinementDialog
          idea={current}
          pending={start.isPending}
          error={startError}
          changed={startChanged}
          onConfirm={() => start.mutate(current.context_revision)}
          onCancel={() => setConfirmingStart(false)}
        />
      )}
      {restartFrom && (
        <RestartDialog
          ideaId={current.id}
          messageId={restartFrom}
          onStart={() => clearErrors()}
          onClose={() => setRestartFrom(null)}
        />
      )}
    </Stack>
  );
}
