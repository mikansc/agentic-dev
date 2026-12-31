import { AlertTriangle, FileText, History, Paperclip, RotateCcw } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { Badge, BulletList, Button, Markdown, Muted, Notice, Row, SmartLink, Stack, Text } from '../ui';
import type { AnswersPayload, DiscoverAnswer, IdeaMessage, IdeaTurnFallback, PrdStatus } from '../../types/api';
import { CompactFallbackNotice, type PrimaryLogsSource } from '../runs/FallbackPresentation';
import { ChatBubbleSurface } from './ChatBubbleSurface';
import { contextReadOf, isHttpUrl, prdStatusOf, questionsOf, reviewScopeOf } from './ideaState';
import { QuestionCard } from './QuestionCard';

const RestartButton = styled(Button)`
  align-self: flex-start;
`;

const ErrorIcon = styled(AlertTriangle)`
  margin-top: ${({ theme }) => theme.space(0.5)};
`;

const SystemLine = styled(Row)`
  align-self: center;
`;

const SystemLineText = styled(Muted)`
  display: inline-flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(1.5)};
`;

const QuestionsStack = styled(Stack)`
  align-self: stretch;
`;

const StatusBadgeEnd = styled(Badge)`
  align-self: flex-end;
`;

const RetryButton = styled(Button)`
  margin-left: ${({ theme }) => theme.space(1.5)};
`;

interface Props {
  message: IdeaMessage;
  /** Answers recorded for a questions card (read-only mode). */
  answers?: AnswersPayload;
  /** Only the user's latest failed message can be resent. */
  canRetry?: boolean;
  onRetry?: () => void;
  retrying?: boolean;
  /** An error message of the latest failed retryable turn (chat, close or tech_close), which can run again. */
  canRetryTurn?: boolean;
  onRetryTurn?: () => void;
  retryingTurn?: boolean;
  /** Restarts the conversation from this agent reply; the page passes it only while a restart is possible. */
  onRestart?: () => void;
  onAnswer?: (answers: DiscoverAnswer[]) => void;
  answerDisabled?: boolean;
  /** Link of the PRD review, for a ready prd_status line. */
  reviewHref?: string;
  /** History state the review link carries (the Discover view of origin). */
  reviewState?: unknown;
  /** Texts of the prd_status line; the technical conversation generates decisions, not a PRD (feature 029). */
  statusText?: Record<PrdStatus, string>;
  /** Renders the body as untrusted Markdown (the idea's own text, the first user message); plain text otherwise. */
  markdownBody?: boolean;
  /** Compact fallback metadata when this message is the single anchor for its turn (epic 3d2a411e, D7). */
  fallback?: IdeaTurnFallback;
  /** Lazy source for the failed primary attempt's logs, fetched only when expanded. */
  fallbackLogs?: PrimaryLogsSource;
}

/** Agent replies the conversation can restart from (recomeçar conversas, D11). */
export function isRestartable(message: IdeaMessage): boolean {
  return message.author === 'agent' && (message.kind === 'text' || message.kind === 'questions');
}

const PRD_TEXT: Record<PrdStatus, string> = {
  generating: 'Gerando PRD…',
  ready: 'PRD gerado',
  failed: 'Falha ao gerar PRD',
  empty: 'Nenhuma novidade foi gerada',
};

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
  reviewState,
  statusText = PRD_TEXT,
  markdownBody = false,
  fallback,
  fallbackLogs,
}: Props) {
  const { author, kind, body, state } = message;
  const fallbackNotice = fallback ? <CompactFallbackNotice fallback={fallback} logs={fallbackLogs} /> : null;
  const restart = onRestart && isRestartable(message) && (
    <RestartButton
      type="button"
      $variant="ghost"
      $size="sm"
      onClick={onRestart}
      data-testid="restart-from"
    >
      <History size={12} aria-hidden /> Recomeçar daqui
    </RestartButton>
  );

  if (kind === 'error') {
    const notice = (
      <Notice
        $tone="danger"
        role="alert"
        data-testid="message-error"
        icon={<ErrorIcon size={14} aria-hidden />}
        action={
          canRetryTurn && onRetryTurn ? (
            <Button type="button" $variant="ghost" onClick={onRetryTurn} disabled={retryingTurn}>
              <RotateCcw size={12} aria-hidden /> Tentar novamente
            </Button>
          ) : undefined
        }
      >
        <Text $whiteSpace="pre-wrap">{body}</Text>
      </Notice>
    );
    return fallbackNotice ? (
      <Stack $gap={2}>
        {notice}
        {fallbackNotice}
      </Stack>
    ) : (
      notice
    );
  }

  if (kind === 'prd_status') {
    const status = prdStatusOf(message) ?? 'generating';
    const line = (
      <SystemLine $gap={1} $align="center" data-testid="message-prd-status" data-prd-status={status}>
        <SystemLineText>
          <FileText size={13} aria-hidden />
          {statusText[status]}
          {status === 'failed' && body && body !== statusText.failed && <span>({body})</span>}
          {status === 'ready' && reviewHref && (
            <>
              {' — '}
              <Link to={reviewHref} state={reviewState}>
                Revisar
              </Link>
            </>
          )}
        </SystemLineText>
      </SystemLine>
    );
    return fallbackNotice ? (
      <Stack $gap={1}>
        {line}
        {fallbackNotice}
      </Stack>
    ) : (
      line
    );
  }

  if (kind === 'context') {
    const read = contextReadOf(message);
    const files = read?.files ?? [];
    const links = read?.links ?? [];
    const names = [
      ...files.map((file) => <span key={file.id}>{file.name}</span>),
      ...links.map((link) =>
        isHttpUrl(link.url) ? (
          <SmartLink key={link.id} href={link.url} external>
            {link.title ?? link.url}
          </SmartLink>
        ) : (
          <span key={link.id}>{link.title ?? link.url}</span>
        ),
      ),
    ];
    return (
      <Stack $gap={0.5} $align="center" data-testid="message-context">
        <SystemLineText>
          <Paperclip size={13} aria-hidden />
          {body}
        </SystemLineText>
        {names.length > 0 && (
          <Muted $align="center" $overflowWrap="anywhere">
            {names.map((name, index) => (
              <span key={name.key}>
                {index > 0 && ' · '}
                {name}
              </span>
            ))}
          </Muted>
        )}
      </Stack>
    );
  }

  if (kind === 'review_scope') {
    const items = reviewScopeOf(message)?.items ?? [];
    return (
      <Notice $tone="warning" $dashed data-testid="message-review-scope">
        <strong>Rodada de revisão: {items.map((item) => item.key).join(', ')}</strong>
        {items.some((item) => item.comment) && (
          <BulletList $tone="muted">
            {items
              .filter((item) => item.comment)
              .map((item) => (
                <li key={item.key}>
                  {item.key}: {item.comment}
                </li>
              ))}
          </BulletList>
        )}
      </Notice>
    );
  }

  if (kind === 'questions') {
    const payload = questionsOf(message);
    return (
      <QuestionsStack $gap={2} $maxWidth={760} data-testid="message-questions">
        {body?.trim() && (
          <ChatBubbleSurface $mine={false}>
            <Markdown>{body}</Markdown>
          </ChatBubbleSurface>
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
        {fallbackNotice}
      </QuestionsStack>
    );
  }

  const mine = author === 'user';
  return (
    <>
      <ChatBubbleSurface $mine={mine} data-testid={`message-${kind}`} data-author={author}>
        {kind === 'answers' && <Muted>Respostas enviadas</Muted>}
        {mine && markdownBody ? (
          <Markdown variant="untrusted" preserveBreaks>{body ?? ''}</Markdown>
        ) : mine || author === 'system' ? (
          <Text as="div" $size="base" $whiteSpace="pre-wrap" $overflowWrap="anywhere">
            {body}
          </Text>
        ) : (
          <Markdown>{body ?? ''}</Markdown>
        )}
      </ChatBubbleSurface>
      {restart}
      {mine && state === 'interrupted' && (
        <StatusBadgeEnd $tone="warning" $variant="outline">
          interrompida
        </StatusBadgeEnd>
      )}
      {mine && state === 'failed' && (
        <StatusBadgeEnd $tone="danger" $variant="outline">
          falhou
          {canRetry && onRetry && (
            <RetryButton type="button" $variant="ghost" onClick={onRetry} disabled={retrying}>
              <RotateCcw size={12} aria-hidden /> Reenviar
            </RetryButton>
          )}
        </StatusBadgeEnd>
      )}
      {fallbackNotice}
    </>
  );
}
