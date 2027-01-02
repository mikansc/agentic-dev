import { projectPath } from '../../routes/paths';
import type { TaskCard } from '../../types/api';
import type { ToastContent } from '../ui';

/** Statuses of a card with a job running, queued or waiting for a slot or the clone. */
const ACTIVE_STATUSES: ReadonlySet<string> = new Set(['running', 'waiting_slot', 'waiting_clone', 'queued']);

const STATUS_NOTES: Record<string, string> = {
  running: 'Agentes da coluna acionados.',
  waiting_slot: 'Aguardando vaga para iniciar os agentes.',
  waiting_clone: 'Aguardando o clone do repositório para iniciar os agentes.',
  queued: 'Na fila: aguardando um runner online para iniciar os agentes.',
  failed: 'A execução dos agentes falhou.',
};

/**
 * The toast after a card was moved (D6), built from the card the server answered with: where it went and, when
 * the move started (or tried to start) the column's agents, how that went. An archived card links to Finalizados.
 * `archivesOnSuccess` is true when the column is the final one with the auto-archive option on.
 */
export function moveResultMessage(card: TaskCard, columnName: string, archivesOnSuccess = false): ToastContent {
  if (card.is_archived) {
    return {
      message: `${card.key} movido para ${columnName} e arquivado.`,
      action: { label: 'Ver Finalizados', to: projectPath(card.project_id, 'finished') },
    };
  }
  const parts = [`${card.key} movido para ${columnName}.`];
  const note = STATUS_NOTES[card.status];
  if (note) parts.push(note);
  if (ACTIVE_STATUSES.has(card.status) && archivesOnSuccess) {
    parts.push('O card será arquivado quando a execução terminar.');
  }
  return { message: parts.join(' ') };
}
