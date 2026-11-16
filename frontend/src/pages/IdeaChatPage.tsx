import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import styled from 'styled-components';
import { ChatInput } from '../components/discover/ChatInput';
import { ChatThread } from '../components/discover/ChatThread';
import { AgentMissingNotice, isAgentMissing, Notice, useDiscoverAgentMissing } from '../components/discover/DiscoverNotices';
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
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useRunnerOnline } from '../hooks/useRunnerOnline';
import { queryKeys } from '../hooks/useWebSocket';
import { epicPath, ideaReviewPath, projectPath, SECTION_LABELS } from '../routes/paths';
import { api, errorCode, errorMessage } from '../services/api';
import { ErrorText, Muted, Panel } from '../styles/ui';
import type { DiscoverAnswer, Epic, Idea } from '../types/api';

const Page = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
  max-width: 1200px;
`;

// The card comes first in the DOM; only the grid areas change at the breakpoint, so the chat never remounts.
const Layout = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  grid-template-areas: 'chat side';
  gap: ${({ theme }) => theme.space(4)};
  align-items: start;

  @media (max-width: 900px) {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: 'side' 'chat';
  }
`;

const ChatColumn = styled.div`
  grid-area: chat;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
`;

const Banner = styled.div`
  padding: 10px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.success};
  color: ${({ theme }) => theme.colors.text};
  font-size: 13px;
  a { color: ${({ theme }) => theme.colors.primary}; font-weight: 600; margin-left: 6px; }
`;

const CONFLICT_TEXT: Record<string, string> = {
  turn_in_progress: 'O agente ainda está respondendo. Aguarde o fim do turno.',
  questions_pending: 'Responda às perguntas acima antes de escrever.',
  runner_offline: 'Runner offline: conecte um runner ao projeto para continuar.',
  idea_not_refining: 'Esta ideia não está mais em refinamento.',
  not_retryable: 'Só a última mensagem ou o último turno que falhou pode ser tentado novamente.',
  turn_not_running: 'O turno já terminou.',
  answers_invalid: 'Respostas inválidas: responda todas as perguntas.',
};

function actionError(error: unknown): string {
  const code = errorCode(error);
  return (code && CONFLICT_TEXT[code]) || errorMessage(error);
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
  const online = useRunnerOnline(project.id);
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
  const send = useMutation({ mutationFn: (text: string) => api.sendIdeaMessage(ideaId, text), onSuccess: apply });
  const answer = useMutation({
    mutationFn: ({ messageId, answers }: { messageId: string; answers: DiscoverAnswer[] }) =>
      api.answerIdeaQuestions(ideaId, messageId, answers),
    onSuccess: apply,
  });
  const retry = useMutation({ mutationFn: (messageId: string) => api.retryIdeaMessage(ideaId, messageId), onSuccess: apply });
  const retryTurn = useMutation({ mutationFn: (turnId: string) => api.retryIdeaTurn(ideaId, turnId), onSuccess: apply });
  const cancel = useMutation({ mutationFn: (turnId: string) => api.cancelIdeaTurn(ideaId, turnId), onSuccess: apply });
  const close = useMutation({ mutationFn: () => api.closeIdea(ideaId), onSuccess: apply });
  const discard = useMutation({ mutationFn: () => api.discardIdea(ideaId), onSuccess: apply });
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

  if (idea.isLoading) return <Muted>Carregando ideia…</Muted>;
  if (isAxiosError(idea.error) && idea.error.response?.status === 404) {
    return (
      <Panel>
        <Muted>
          Ideia não encontrada. <Link to={projectPath(project.id, 'discover')}>Voltar às ideias</Link>
        </Muted>
      </Panel>
    );
  }
  if (idea.error || !idea.data) return <ErrorText>{errorMessage(idea.error)}</ErrorText>;

  const current = idea.data;
  const refining = current.status === 'refining';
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
    chatBlockReason(current, online) ?? (missing ? <AgentMissingNotice projectId={project.id} /> : null);

  return (
    <Page>
      <IdeaHeader idea={current} />
      <Layout>
        <IdeaSideCard
          idea={current}
          runnerOnline={online}
          onClose={() => close.mutate()}
          closing={close.isPending}
          onDiscard={() => discard.mutateAsync()}
          discarding={discard.isPending}
          discardError={discard.error ? actionError(discard.error) : null}
        />
        <ChatColumn>
          {prdReady && current.draft && refining && (
            <Banner role="status">
              PRD gerado.
              <Link to={reviewHref}>Revisar PRD</Link>
            </Banner>
          )}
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
                answerDisabled={!online || Boolean(turn) || answer.isPending || missing}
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
          {lastError && !isAgentMissing(lastError) && <ErrorText role="alert">{actionError(lastError)}</ErrorText>}
          {refining ? (
            <ChatInput onSend={(text) => send.mutateAsync(text)} blockedReason={blockedReason} pending={send.isPending} />
          ) : (
            <Notice $tone="muted" role="status" data-testid="read-only-banner">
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
      {restartFrom && <RestartDialog ideaId={current.id} messageId={restartFrom} onClose={() => setRestartFrom(null)} />}
    </Page>
  );
}
