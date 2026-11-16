import { AlertTriangle, FileText, History, RotateCcw } from 'lucide-react';
import { Link } from 'react-router';
import styled, { css } from 'styled-components';
import { Button, Muted } from '../../styles/ui';
import type { AnswersPayload, DiscoverAnswer, IdeaMessage, PrdStatus } from '../../types/api';
import { Markdown } from '../common/Markdown';
import { prdStatusOf, questionsOf, reviewScopeOf } from './ideaState';
import { QuestionCard } from './QuestionCard';

const Bubble = styled.div<{ $mine: boolean }>`
  max-width: min(720px, 100%);
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 14px;
  border-radius: ${({ theme }) => theme.radii.md};
  border: 1px solid ${({ theme }) => theme.colors.border};
  ${({ $mine, theme }) =>
    $mine
      ? css`
          align-self: flex-end;
          background: ${theme.colors.primaryMuted};
          border-color: transparent;
        `
      : css`
          align-self: flex-start;
          background: ${theme.colors.surface};
        `}
`;

const Plain = styled.div`
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 14px;
`;

const Alert = styled.div`
  align-self: stretch;
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.danger};
  color: ${({ theme }) => theme.colors.danger};
  font-size: 13px;
  white-space: pre-wrap;
`;

const SystemLine = styled.div`
  align-self: center;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
  a { color: ${({ theme }) => theme.colors.primary}; }
`;

const Seal = styled.span<{ $tone: 'warning' | 'danger' }>`
  align-self: flex-end;
  font-size: 11px;
  color: ${({ $tone, theme }) => theme.colors[$tone]};
`;

/** The system card opening a review round of the technical conversation (feature 029). */
const ScopeCard = styled.div`
  align-self: stretch;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px dashed ${({ theme }) => theme.colors.warning};
  font-size: 13px;
  ul { margin: 0; padding-left: 18px; color: ${({ theme }) => theme.colors.textMuted}; }
`;

const RestartButton = styled(Button)`
  align-self: flex-start;
  font-size: 12px;
`;

const Wide = styled.div`
  align-self: stretch;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 760px;
`;

interface Props {
  message: IdeaMessage;
  /** Answers recorded for a questions card (read-only mode). */
  answers?: AnswersPayload;
  /** Only the user's latest failed message can be resent. */
  canRetry?: boolean;
  onRetry?: () => void;
  retrying?: boolean;
  /** An error message of the latest failed chat turn, which can run again on the same message. */
  canRetryTurn?: boolean;
  onRetryTurn?: () => void;
  retryingTurn?: boolean;
  /** Restarts the conversation from this agent reply; the page passes it only while a restart is possible. */
  onRestart?: () => void;
  onAnswer?: (answers: DiscoverAnswer[]) => void;
  answerDisabled?: boolean;
  /** Link of the PRD review, for a ready prd_status line. */
  reviewHref?: string;
  /** Texts of the prd_status line; the technical conversation generates decisions, not a PRD (feature 029). */
  statusText?: Record<PrdStatus, string>;
}

/** Agent replies the conversation can restart from (recomeçar conversas, D11). */
export function isRestartable(message: IdeaMessage): boolean {
  return message.author === 'agent' && (message.kind === 'text' || message.kind === 'questions');
}

const PRD_TEXT: Record<PrdStatus, string> = { generating: 'Gerando PRD…', ready: 'PRD gerado', failed: 'Falha ao gerar PRD' };

export function MessageBubble({
  message,
  answers,
  canRetry,
  onRetry,
  retrying,
  canRetryTurn,
  onRetryTurn,
  retryingTurn,
  onRestart,
  onAnswer,
  answerDisabled,
  reviewHref,
  statusText = PRD_TEXT,
}: Props) {
  const { author, kind, body, state } = message;
  const restart = onRestart && isRestartable(message) && (
    <RestartButton type="button" $variant="ghost" onClick={onRestart} data-testid="restart-from">
      <History size={12} aria-hidden /> Recomeçar daqui
    </RestartButton>
  );

  if (kind === 'error') {
    return (
      <Alert role="alert" data-testid="message-error">
        <AlertTriangle size={14} aria-hidden style={{ flexShrink: 0, marginTop: 2 }} />
        <span style={{ flex: 1 }}>{body}</span>
        {canRetryTurn && onRetryTurn && (
          <Button type="button" $variant="ghost" onClick={onRetryTurn} disabled={retryingTurn}>
            <RotateCcw size={12} aria-hidden /> Tentar novamente
          </Button>
        )}
      </Alert>
    );
  }

  if (kind === 'prd_status') {
    const status = prdStatusOf(message) ?? 'generating';
    return (
      <SystemLine data-testid="message-prd-status" data-prd-status={status}>
        <FileText size={13} aria-hidden />
        {statusText[status]}
        {status === 'failed' && body && body !== statusText.failed && <span>({body})</span>}
        {status === 'ready' && reviewHref && (
          <>
            {' — '}
            <Link to={reviewHref}>Revisar</Link>
          </>
        )}
      </SystemLine>
    );
  }

  if (kind === 'review_scope') {
    const items = reviewScopeOf(message)?.items ?? [];
    return (
      <ScopeCard data-testid="message-review-scope">
        <strong>Rodada de revisão: {items.map((item) => item.key).join(', ')}</strong>
        {items.some((item) => item.comment) && (
          <ul>
            {items
              .filter((item) => item.comment)
              .map((item) => (
                <li key={item.key}>
                  {item.key}: {item.comment}
                </li>
              ))}
          </ul>
        )}
      </ScopeCard>
    );
  }

  if (kind === 'questions') {
    const payload = questionsOf(message);
    return (
      <Wide data-testid="message-questions">
        {body?.trim() && (
          <Bubble $mine={false}>
            <Markdown>{body}</Markdown>
          </Bubble>
        )}
        {payload && (
          <QuestionCard
            name={message.id}
            questions={payload.questions}
            answered={payload.answered}
            answers={answers?.answers}
            onSubmit={onAnswer}
            disabled={answerDisabled}
          />
        )}
        {restart}
      </Wide>
    );
  }

  const mine = author === 'user';
  return (
    <>
      <Bubble $mine={mine} data-testid={`message-${kind}`} data-author={author}>
        {kind === 'answers' && <Muted>Respostas enviadas</Muted>}
        {mine || author === 'system' ? <Plain>{body}</Plain> : <Markdown>{body ?? ''}</Markdown>}
      </Bubble>
      {restart}
      {mine && state === 'interrupted' && <Seal $tone="warning">interrompida</Seal>}
      {mine && state === 'failed' && (
        <Seal $tone="danger">
          falhou
          {canRetry && onRetry && (
            <Button type="button" $variant="ghost" onClick={onRetry} disabled={retrying} style={{ marginLeft: 6 }}>
              <RotateCcw size={12} aria-hidden /> Reenviar
            </Button>
          )}
        </Seal>
      )}
    </>
  );
}
