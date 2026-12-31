import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { ErrorText, Muted } from '../ui';
import type { DiscoverAnswer, Idea, PrdStatus } from '../../types/api';
import { ChatInput } from '../discover/ChatInput';
import { ChatThread } from '../discover/ChatThread';
import {
  answersByQuestion,
  chatBlockReason,
  pendingQuestions,
  retryableError,
  retryableMessage,
} from '../discover/ideaState';
import { MessageBubble } from '../discover/MessageBubble';
import { mapFallbacksToAnchorMessages } from '../runs/FallbackPresentation';
import { RestartDialog } from '../discover/RestartDialog';
import { ThinkingIndicator } from '../discover/ThinkingIndicator';

export const TECH_STATUS_TEXT: Record<PrdStatus, string> = {
  generating: 'Gerando decisões técnicas…',
  ready: 'Decisões técnicas geradas',
  failed: 'Falha ao gerar as decisões técnicas',
  empty: 'Nenhuma decisão nova foi adicionada; continue a conversa ou cancele a rodada',
};

const CONFLICT_TEXT: Record<string, string> = {
  turn_in_progress: 'O agente ainda está respondendo. Aguarde o fim do turno.',
  questions_pending: 'Responda às perguntas acima antes de escrever.',
  runner_offline: 'Runner offline: conecte um runner ao projeto para continuar.',
  round_not_open: 'Nenhuma rodada do refinamento técnico está aberta.',
  round_open: 'Feche a rodada do refinamento técnico antes de continuar.',
  technical_changed: 'O épico técnico mudou; recarregue.',
  not_retryable: 'Só a última mensagem ou o último turno que falhou pode ser tentado novamente.',
  turn_not_running: 'O turno já terminou.',
  answers_invalid: 'Respostas inválidas: responda todas as perguntas.',
  product_in_review: 'O produto do épico está em revisão: confirme o PRD novo antes de continuar.',
  epic_state: 'Só é possível recomeçar o refinamento técnico de um épico em planejamento.',
};

export function technicalError(error: unknown): string {
  const code = errorCode(error);
  return (code && CONFLICT_TEXT[code]) || dispatchErrorMessage(error);
}

interface Props {
  conversationId: string;
  /** A round is open: the user can write. Otherwise the conversation is shown read-only. */
  open: boolean;
  /** Why the open round cannot go on now (the product in review, D6): the input says so and answers wait. */
  blockedReason?: ReactNode;
  /** The epic is in planning with its product not in review: agent replies offer "Recomeçar daqui" (RF-13, D9). */
  restartable?: boolean;
  /** Called when any chat action starts so the parent can clear sibling errors (e.g. closeTechnical). */
  onActionStart?: () => void;
  /** Incrementing key to clear transient chat mutation errors from the parent without triggering onActionStart. */
  clearErrorsKey?: number;
}

/**
 * The technical conversation (feature 029): the Discover chat, driven by the same routes, on the epic's
 * `technical` idea. Messages are accepted only while a round is open.
 */
export function TechnicalChat({
  conversationId,
  open,
  blockedReason,
  restartable = false,
  onActionStart,
  clearErrorsKey,
}: Props) {
  const queryClient = useQueryClient();
  const idea = useQuery({ queryKey: queryKeys.idea(conversationId), queryFn: () => api.getIdea(conversationId) });
  const turnFallbacks = useQuery({
    queryKey: queryKeys.ideaTurnFallbacks(conversationId),
    queryFn: () => api.getIdeaTurnFallbacks(conversationId),
    enabled: Boolean(conversationId) && Boolean(idea.data),
  });
  const fallbackByMessageId = useMemo(
    () => (idea.data ? mapFallbacksToAnchorMessages(idea.data.messages, turnFallbacks.data) : new Map()),
    [idea.data, turnFallbacks.data],
  );

  const apply = (next: Idea) => queryClient.setQueryData(queryKeys.idea(next.id), next);
  const send = useMutation({
    mutationFn: (text: string) => api.sendIdeaMessage(conversationId, text),
    onMutate: () => clearErrors('send'),
    onSuccess: apply,
  });
  const answer = useMutation({
    mutationFn: ({ messageId, answers }: { messageId: string; answers: DiscoverAnswer[] }) =>
      api.answerIdeaQuestions(conversationId, messageId, answers),
    onMutate: () => clearErrors('answer'),
    onSuccess: apply,
  });
  const retry = useMutation({
    mutationFn: (messageId: string) => api.retryIdeaMessage(conversationId, messageId),
    onMutate: () => clearErrors('retry'),
    onSuccess: apply,
  });
  const retryTurn = useMutation({
    mutationFn: (turnId: string) => api.retryIdeaTurn(conversationId, turnId),
    onMutate: () => clearErrors('retryTurn'),
    onSuccess: apply,
  });
  const cancel = useMutation({
    mutationFn: (turnId: string) => api.cancelIdeaTurn(conversationId, turnId),
    onMutate: () => clearErrors('cancel'),
    onSuccess: apply,
  });
  const clearErrors = (active?: 'send' | 'answer' | 'retry' | 'retryTurn' | 'cancel') => {
    onActionStart?.();
    const mutations = { send, answer, retry, retryTurn, cancel };
    for (const [key, mutation] of Object.entries(mutations)) {
      if (key !== active) mutation.reset();
    }
  };
  const clearLocalRef = useRef<() => void>(() => {});
  clearLocalRef.current = () => {
    send.reset();
    answer.reset();
    retry.reset();
    retryTurn.reset();
    cancel.reset();
  };
  useEffect(() => {
    if (clearErrorsKey) clearLocalRef.current();
  }, [clearErrorsKey]);
  // The agent reply the restart dialog is open for.
  const [restartFrom, setRestartFrom] = useState<string | null>(null);

  if (idea.error) return <ErrorText role="alert">{errorMessage(idea.error)}</ErrorText>;
  if (!idea.data) return <Muted>Carregando conversa…</Muted>;

  const current = idea.data;
  const turn = current.active_turn;
  const pending = pendingQuestions(current);
  const retryable = retryableMessage(current);
  const retryableErr = retryableError(current);
  const answers = answersByQuestion(current);
  const lastError = [send, answer, retry, retryTurn, cancel].find((m) => m.error)?.error;
  const writable = open && !blockedReason;

  return (
    <>
      <ChatThread
        messages={current.messages}
        renderMessage={(m) => {
          const fb = fallbackByMessageId.get(m.id);
          return (
            <MessageBubble
              message={m}
              answers={answers.get(m.id)}
              canRetry={writable && !turn && retryable?.id === m.id}
              onRetry={() => retry.mutate(m.id)}
              retrying={retry.isPending}
              canRetryTurn={writable && !turn && retryableErr?.id === m.id}
              onRetryTurn={() => m.turn_id && retryTurn.mutate(m.turn_id)}
              retryingTurn={retryTurn.isPending}
              onAnswer={open && pending?.id === m.id ? (a) => answer.mutate({ messageId: m.id, answers: a }) : undefined}
              answerDisabled={Boolean(turn) || answer.isPending || Boolean(blockedReason)}
              statusText={TECH_STATUS_TEXT}
              onRestart={restartable && !turn ? () => setRestartFrom(m.id) : undefined}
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
      {lastError && <ErrorText role="alert">{technicalError(lastError)}</ErrorText>}
      {open && (
        <ChatInput
          onSend={(text) => send.mutateAsync(text)}
          blockedReason={blockedReason || chatBlockReason(current)}
          pending={send.isPending}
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
    </>
  );
}

/** Whether the conversation has a turn running or questions to answer (closing the round must wait). */
export function useConversationBusy(conversationId: string | null): boolean {
  const idea = useQuery({
    queryKey: queryKeys.idea(conversationId ?? ''),
    queryFn: () => api.getIdea(conversationId!),
    enabled: Boolean(conversationId),
  });
  return Boolean(idea.data && (idea.data.active_turn || pendingQuestions(idea.data)));
}
