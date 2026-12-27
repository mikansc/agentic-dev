import type {
  AnswersPayload,
  ContextReadPayload,
  Idea,
  IdeaMessage,
  IdeaStatus,
  PrdStatus,
  PrdStatusPayload,
  QuestionsPayload,
  ReviewScopePayload,
} from '../../types/api';

export const IDEA_STATUS_LABELS: Record<IdeaStatus, string> = {
  awaiting: 'Aguardando refinamento',
  refining: 'Em refinamento',
  closed: 'Fechada',
  discarded: 'Descartada',
};

/** Longest idea text the backend accepts (after trimming). */
export const MAX_IDEA_LENGTH = 20_000;

/** Longest idea title the backend accepts, counted in code points (after normalizing). */
export const MAX_IDEA_TITLE_LENGTH = 120;

/** Each run of line breaks and tabs becomes one space; the ends are kept (what a paste inserts mid-word needs them). */
export const collapseTitleBreaks = (value: string): string => value.replace(/[\r\n\t]+/g, ' ');

/** The title as the backend stores it (`normalize_idea_title`): breaks collapsed, the ends trimmed. */
export const normalizeIdeaTitle = (value: string): string => collapseTitleBreaks(value).trim();

/** Length in code points, the way the backend counts (an emoji is one character, not two). */
export const titleLength = (value: string): number => Array.from(value).length;

export const BLOCK_TURN = 'Aguardando o agente…';
export const BLOCK_QUESTIONS = 'Responda às perguntas acima';
export const BLOCK_NOT_STARTED = 'Inicie o refinamento para conversar com o agente';
export const AGENT_MISSING = 'Nenhum agente de Discover configurado';

/** Why **Iniciar refinamento** is unavailable: the project has no agent, or the text is being edited. */
export type StartBlock = 'agent' | 'editing';
export const START_BLOCK_TEXT: Record<StartBlock, string> = {
  agent: 'Sem um agente de Discover no projeto, o refinamento não pode começar. Configure um agente em Propriedades → Pipelines → Discover.',
  editing: 'Salve ou cancele a edição do texto antes de iniciar o refinamento.',
};

export const questionsOf = (m: IdeaMessage): QuestionsPayload | null =>
  m.kind === 'questions' && m.payload && 'questions' in m.payload ? m.payload : null;

export const answersOf = (m: IdeaMessage): AnswersPayload | null =>
  m.kind === 'answers' && m.payload && 'answers' in m.payload ? m.payload : null;

export const reviewScopeOf = (m: IdeaMessage): ReviewScopePayload | null =>
  m.kind === 'review_scope' && m.payload && 'items' in m.payload ? m.payload : null;

export const contextReadOf = (m: IdeaMessage): ContextReadPayload | null =>
  m.kind === 'context' && m.payload && 'files' in m.payload ? m.payload : null;

/** Only `http(s)` addresses become links: anything else is shown as plain text. */
export const isHttpUrl = (url: string): boolean => /^https?:\/\//i.test(url);

export const prdStatusOf = (m: IdeaMessage): PrdStatus | null =>
  m.kind === 'prd_status' && m.payload && 'status' in m.payload ? (m.payload as PrdStatusPayload).status : null;

/** The questions card still waiting for answers (the most recent one), if any. */
export function pendingQuestions(idea: Idea): IdeaMessage | null {
  for (let i = idea.messages.length - 1; i >= 0; i -= 1) {
    const m = idea.messages[i]!;
    const q = questionsOf(m);
    if (q && !q.answered) return m;
  }
  return null;
}

/**
 * The user's latest message, when it failed: the only one that can be resent. None while the failed turn
 * itself can be retried ("Tentar novamente"), so one failure never shows two retry buttons.
 */
export function retryableMessage(idea: Idea): IdeaMessage | null {
  if (idea.retry_turn_id) return null;
  for (let i = idea.messages.length - 1; i >= 0; i -= 1) {
    const m = idea.messages[i]!;
    if (m.author === 'user') return m.state === 'failed' ? m : null;
  }
  return null;
}

/** The error message of the failed turn that can be retried, if any. */
export function retryableError(idea: Idea): IdeaMessage | null {
  if (!idea.retry_turn_id) return null;
  return idea.messages.find((m) => m.kind === 'error' && m.turn_id === idea.retry_turn_id) ?? null;
}

/** Status of the latest PRD generation, if the idea was ever closed. */
export function latestPrdStatus(idea: Idea): PrdStatus | null {
  for (let i = idea.messages.length - 1; i >= 0; i -= 1) {
    const status = prdStatusOf(idea.messages[i]!);
    if (status) return status;
  }
  return null;
}

/** Answers sent for each questions card, by the card's message id. */
export function answersByQuestion(idea: Idea): Map<string, AnswersPayload> {
  const map = new Map<string, AnswersPayload>();
  for (const m of idea.messages) {
    const a = answersOf(m);
    if (a) map.set(a.question_message_id, a);
  }
  return map;
}

/** Why the free-text input is blocked, or null when the user can write. Closed ideas show a banner instead. */
export function chatBlockReason(idea: Idea): string | null {
  if (idea.status === 'awaiting') return BLOCK_NOT_STARTED;
  if (idea.active_turn) return BLOCK_TURN;
  if (pendingQuestions(idea)) return BLOCK_QUESTIONS;
  return null;
}

/** "há 5 minutos", "ontem"… relative to `now`. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  const rtf = new Intl.RelativeTimeFormat('pt-BR', { numeric: 'auto' });
  const abs = Math.abs(seconds);
  if (abs < 45) return 'agora';
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), 'minute');
  if (abs < 86400) return rtf.format(Math.round(seconds / 3600), 'hour');
  if (abs < 86400 * 30) return rtf.format(Math.round(seconds / 86400), 'day');
  return new Date(iso).toLocaleDateString('pt-BR');
}
