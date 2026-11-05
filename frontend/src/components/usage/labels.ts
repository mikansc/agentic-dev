import type { UsageAgentOption, UsageAgentRow, UsageRunStatus, UsageState } from '../../types/api';

/** Shown next to every dollar value: the CLI's estimate is not what a subscription is billed. */
export const ESTIMATE_LABEL = 'custo estimado (preço de API)';
export const ESTIMATE_HINT =
  'Calculado pelo Claude Code com preços de API. Em assinatura Pro/Max não corresponde ao valor cobrado.';
export const OTHERS_KEY = 'others';
export const OTHERS_LABEL = 'Outros';

/** "Agente · Projeto", marked when the agent was deleted (agents of different projects may share a name). */
export function agentLabel(agent: Pick<UsageAgentRow | UsageAgentOption, 'name' | 'project_name' | 'deleted'>): string {
  return `${agent.name} · ${agent.project_name}${agent.deleted ? ' (excluído)' : ''}`;
}

export const STATE_LABELS: Record<UsageState, string> = { complete: 'completo', partial: 'parcial', none: 'sem dados' };
export const RUN_STATUS_LABELS: Record<UsageRunStatus, string> = { success: 'Sucesso', failed: 'Falha', cancelled: 'Cancelada' };

/** Status text of a call; the API sends it as text, so an unknown one is shown as it comes. */
export function callStatusLabel(status: string): string {
  return RUN_STATUS_LABELS[status as UsageRunStatus] ?? status;
}
