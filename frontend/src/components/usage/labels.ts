import type { UsageAgentOption, UsageAgentRow } from '../../types/api';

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
