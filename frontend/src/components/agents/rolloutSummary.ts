import type { ActionsRolloutSummary, Agent, ManifestRolloutSummary, RolloutSummary } from '../../types/api';

/**
 * The rollout summary to show for `agent`: only while the agent is still on the version the rollout gave it
 * (migrations 0063 and 0068, epics 1cc2aba3 and 04edd5a0). Any later edit bumps the version and hides the note.
 */
export function activeRolloutSummary(agent: Pick<Agent, 'version' | 'rollout_summary'>): RolloutSummary | null {
  const summary = agent.rollout_summary;
  return summary && summary.version === agent.version ? summary : null;
}

function list(items: readonly string[]): string {
  return items.length > 0 ? items.join(', ') : 'nenhuma';
}

function manifestNoteLines(summary: ManifestRolloutSummary): string[] {
  const { read, produce } = summary.manifest;
  const sources = [
    read.card && 'card',
    read.epic && 'épico',
    read.default_fields.length > 0 && `handoff (${read.source === 'previous_step' ? 'passo anterior' : 'todos os produtores'})`,
  ]
    .filter(Boolean)
    .join(', ');
  const delivers = produce ? `Entrega: ${produce.default_fields.join(', ') || 'só extras'}.` : 'Não entrega handoff.';
  const lines = [
    `Virada para a v${summary.version}: manifesto de contexto gerado a partir da configuração anterior.`,
    `Lê: ${sources || 'nada'}. ${delivers}`,
  ];
  if (summary.kind === 'clone' && summary.cloned_from) {
    lines.push(`Cópia de "${summary.cloned_from.name}", criada porque o original tinha usos com configurações diferentes.`);
  }
  if (summary.kind === 'default') lines.push('Sem uso em colunas: recebeu o manifesto padrão.');
  for (const clone of summary.clones ?? []) {
    lines.push(`Cópia criada: "${clone.name}" (${clone.board} / ${clone.column}).`);
  }
  return lines;
}

/** One sentence per fact of the summary, in the order the user cares about. */
export function rolloutNoteLines(summary: RolloutSummary): string[] {
  return summary.rollout === '0068' ? manifestNoteLines(summary) : actionsNoteLines(summary);
}

function actionsNoteLines(summary: ActionsRolloutSummary): string[] {
  const days = `${summary.window.days} dias`;
  if (summary.no_history) {
    return [
      `Virada para a v${summary.version}: sem histórico detalhado de uso nos últimos ${days}, então ações e skills ficaram vazias.`,
      `Skills anteriores: ${list(summary.previous_skills)}.`,
    ];
  }
  const lines = [
    `Virada para a v${summary.version}: ações e skills preenchidas com o uso dos últimos ${days}.`,
    `Ações: ${list(summary.filled.actions)}.`,
    `Skills: ${list(summary.filled.skills)} (antes: ${list(summary.previous_skills)}).`,
  ];
  if (summary.removed_forbidden.length > 0) {
    lines.push(`Retiradas por serem proibidas: ${summary.removed_forbidden.join(', ')}.`);
  }
  return lines;
}
