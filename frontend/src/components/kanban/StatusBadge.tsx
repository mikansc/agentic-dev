import type { CardStatus, RequestedBy } from '../../types/api';
import { StatusDotBadge, type StatusTone } from '../ui';

const LABELS: Record<CardStatus, string> = {
  idle: 'Ocioso',
  queued: 'Aguardando runner',
  waiting_slot: 'Aguardando vaga',
  waiting_clone: 'Aguardando clone',
  running: 'Executando',
  ready_for_review: 'Pronto p/ revisão',
  success: 'Concluído',
  failed: 'Falhou',
  runner_disconnected: 'Runner desconectado',
  cancelled: 'Cancelado',
};

/** Card statuses map onto the DS semantic tones; only `running` pulses. */
function tone(status: CardStatus): StatusTone {
  switch (status) {
    case 'running':
      return 'info';
    case 'success':
    case 'ready_for_review':
      return 'success';
    case 'failed':
    case 'runner_disconnected':
      return 'danger';
    case 'queued':
    case 'waiting_slot':
    case 'waiting_clone':
    case 'cancelled':
      return 'warning';
    default:
      return 'neutral';
  }
}

export const WAITING_SLOT_HINT =
  'Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.';

export const WAITING_CLONE_HINT =
  'O projeto não está clonado nas suas máquinas online. Começa sozinho quando o clone terminar.';

const HINTS: Partial<Record<CardStatus, string>> = {
  waiting_slot: WAITING_SLOT_HINT,
  waiting_clone: WAITING_CLONE_HINT,
};

/** Notice of an epic job waiting for a runner slot (features 028 and 029), e.g. "Aguardando vaga — posição 2 na fila". */
export function stageWaitingText(queuePosition: number | null | undefined): string {
  return queuePosition ? `${LABELS.waiting_slot} — posição ${queuePosition} na fila` : LABELS.waiting_slot;
}

export const OWN_RUNNER_LABEL = 'Aguardando seu runner';

/** Whose runner a queued card waits for (D13): "Aguardando seu runner" for the current user's cards,
 * "Aguardando runner de <nome>" for a colleague's; the generic label while either side is unknown. */
export function queuedLabel(requestedBy?: RequestedBy | null, currentUserId?: string | null): string {
  if (!requestedBy || !currentUserId) return LABELS.queued;
  if (requestedBy.id === currentUserId) return OWN_RUNNER_LABEL;
  return `Aguardando runner de ${requestedBy.name ?? 'outro usuário'}`;
}

/** Label of a status; a card waiting for a slot shows its position in the owner's queue, e.g.
 * "Aguardando vaga (posição 1)" — the owner's machines serve all their projects (AD-137). */
export function statusLabel(status: CardStatus, queuePosition?: number | null): string {
  if (status === 'waiting_slot' && queuePosition) {
    return `${LABELS.waiting_slot} (posição ${queuePosition})`;
  }
  return LABELS[status];
}

interface Props {
  status: CardStatus;
  /** Position in the owner's slot queue (features 028 and AD-137); only used with `waiting_slot`. */
  queuePosition?: number | null;
  /** Who requested the card and who is signed in; only used with `queued`, to name whose runner it waits for (D13). */
  requestedBy?: RequestedBy | null;
  currentUserId?: string | null;
}

export function StatusBadge({ status, queuePosition, requestedBy, currentUserId }: Props) {
  return (
    <StatusDotBadge
      $tone={tone(status)}
      $pulse={status === 'running'}
      data-status={status}
      title={HINTS[status]}
    >
      {status === 'queued' ? queuedLabel(requestedBy, currentUserId) : statusLabel(status, queuePosition)}
    </StatusDotBadge>
  );
}
