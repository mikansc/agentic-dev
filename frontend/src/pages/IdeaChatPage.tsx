import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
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
} from '../components/discover/ideaState';
import { MessageBubble } from '../components/discover/MessageBubble';
import { RestartDialog } from '../components/discover/RestartDialog';
import { ThinkingIndicator } from '../components/discover/ThinkingIndicator';
import { useIdeaTextEdit } from '../components/discover/useIdeaTextEdit';
import { useProjectContext } from '../components/layout/ProjectContext';
import { EmptyState, ErrorText, LoadingState, Notice, SmartLink, Stack } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { epicPath, ideaReviewPath, projectPath, SECTION_LABELS } from '../routes/paths';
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
  const { project } = useProjectContext();
  const { ideaId = '' } = useParams();
  const queryClient = useQueryClient();
  const agentMissing = useDiscoverAgentMissing(project.id);
  const idea = useQuery({ queryKey: queryKeys.idea(ideaId), queryFn: () => api.getIdea(ideaId) });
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
  const edit = useIdeaTextEdit(ideaId, idea.data, apply);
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

  if (idea.isLoading) return <LoadingState label="Carregando ideia…" />;
  if (isAxiosError(idea.error) && idea.error.response?.status === 404) {
    return (
      <EmptyState
        title="Ideia não encontrada"
        description="Esta ideia não existe mais ou o endereço está incorreto."
        action={<SmartLink to={projectPath(project.id, 'discover')}>Voltar às ideias</SmartLink>}
      />
    );
  }
  if (idea.error || !idea.data) return <ErrorText>{errorMessage(idea.error)}</ErrorText>;

  const current = idea.data;
  const refining = current.status === 'refining';
  const awaiting = current.status === 'awaiting';
  // An idea discarded while awaiting never reached the agent: its registered text is all there is to read.
  const neverStarted = awaiting || (current.started_at === null && current.messages.length === 0);
  const turn = current.active_turn;
  const pending = pendingQuestions(current);
  const retryable = retryableMessage(current);
  const retryableErr = retryableError(current);
  const answers = answersByQuestion(current);
  const restartable = !turn && (refining || (current.status === 'closed' && canReopen(epic.data)));
  const reviewHref = ideaReviewPath(project.id, current.id);
  const lastError = [send, answer, retry, retryTurn, cancel, close].find((m) => m.error)?.error;
  const missing = agentMissing || [send, answer, retry, retryTurn, close].some((m) => isAgentMissing(m.error));
  const blockedReason =
    chatBlockReason(current) ?? (missing ? <AgentMissingNotice projectId={project.id} /> : null);

  return (
    <Stack $gap={4}>
      <IdeaHeader idea={current} />
      <Layout>
        <IdeaSideCard
          idea={current}
          onClose={() => close.mutate()}
          closing={close.isPending}
          onDiscard={() => discard.mutateAsync()}
          discarding={discard.isPending}
          discardError={discard.error ? actionError(discard.error) : null}
          onIdeaChange={apply}
        />
        <ChatColumn>
          {prdReady && current.draft && refining && (
            <Notice $tone="success" role="status" action={<Link to={reviewHref}>Revisar PRD</Link>}>
              PRD gerado.
            </Notice>
          )}
          <IdeaEditLostNotice idea={current} edit={edit} />
          {neverStarted && (
            <IdeaAwaitingPanel idea={current} edit={edit} error={edit.error ? actionError(edit.error) : null} />
          )}
          {!neverStarted && (
            <ChatThread
              messages={current.messages}
              renderMessage={(m) => (
                <MessageBubble
                  message={m}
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
                />
              )}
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
