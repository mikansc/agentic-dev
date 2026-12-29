import type { CallStepOrigin, UsageAgentOption, UsageAgentRow, UsageRunStatus, UsageState } from '../../types/api';

/** Shown next to every dollar value: the CLI's or catalog estimate is not what a subscription is billed. */
export const ESTIMATE_LABEL = 'custo estimado (preço de API)';
export const ESTIMATE_HINT =
  'Calculado pela CLI ou pelos preços cadastrados de API (no Codex, tokens em cache são cobrados como entrada). Em assinatura Pro/Max ou plano similar não corresponde ao valor cobrado.';
/** Badge of a model cost computed from the catalog price (D8); lines with the CLI cost carry no badge. */
export const CALCULATED_LABEL = 'calculado';
export const CALCULATED_HINT = 'Custo calculado com o preço cadastrado do modelo, não o reportado pela CLI.';
export const MIXED_HINT = 'Parte do custo foi calculada com o preço cadastrado e parte veio da CLI.';
export const MIXED_TOTAL_NOTE =
  'O total soma custo calculado (preço cadastrado) e custo reportado pela CLI.';
export const OTHERS_KEY = 'others';
export const OTHERS_LABEL = 'Outros';

/** "Agente · Projeto" (or "Agente · Global" when consolidated across projects), marked when deleted. */
export function agentLabel(
  agent: Pick<UsageAgentRow | UsageAgentOption, 'name' | 'project_name' | 'deleted' | 'is_global'>,
): string {
  return `${agent.name}${agentScopeSuffix(agent)}`;
}

/** The " · Projeto" (or " · Global") part of the agent label, marked when deleted; shown beside the agent link. */
export function agentScopeSuffix(
  agent: Pick<UsageAgentRow | UsageAgentOption, 'project_name' | 'deleted' | 'is_global'>,
): string {
  const scope = agent.project_name ?? (agent.is_global ? 'Global' : '?');
  return ` · ${scope}${agent.deleted ? ' (excluído)' : ''}`;
}

export const STATE_LABELS: Record<UsageState, string> = { complete: 'completo', partial: 'parcial', none: 'sem dados' };
export const RUN_STATUS_LABELS: Record<UsageRunStatus, string> = { success: 'Sucesso', failed: 'Falha', cancelled: 'Cancelada' };

/** Status text of a call; the API sends it as text, so an unknown one is shown as it comes. */
export function callStatusLabel(status: string): string {
  return RUN_STATUS_LABELS[status as UsageRunStatus] ?? status;
}

/** Shown in place of "0" when the provider sent no token counter for a step. */
export const NOT_REPORTED_LABEL = 'não informado pelo provedor';
export const UNIDENTIFIED_ORIGIN_LABEL = 'origem não identificada';
export const ORIGIN_LABELS: Record<CallStepOrigin, string> = { main: 'agente principal', subagent: 'subagente' };

/** Who made a step; a step without an origin is unidentified, never assumed to be the main agent. */
export function originLabel(origin: CallStepOrigin | null): string {
  return origin === null ? UNIDENTIFIED_ORIGIN_LABEL : ORIGIN_LABELS[origin];
}

export const PARTIAL_SPLIT_NOTE =
  'Divisão parcial: a chamada chegou ao limite de passos coletados, então a divisão cobre só parte dela.';
export const UNIDENTIFIED_SPLIT_NOTE =
  'Não foi possível saber quem fez estes passos. Os tokens somam só os passos coletados e podem não fechar com o total da chamada.';

export const stepCount = (n: number) => (n === 1 ? '1 passo' : `${n} passos`);

/** "N passos sem tokens informados pelo provedor", for the steps whose four counters came zero. */
export const stepsWithoutTokensLabel = (n: number) =>
  `${stepCount(n)} sem tokens informados pelo provedor`;

export const MAIN_ORIGIN_COLUMN = 'Agente principal';
export const SUBAGENT_ORIGIN_COLUMN = 'Subagentes';
export const UNIDENTIFIED_ORIGIN_COLUMN = 'Origem não identificada';
export const PARTIAL_ORIGIN_BADGE = 'parcial';
export const PARTIAL_ORIGIN_HINT =
  'Alguma chamada chegou ao limite de passos coletados: a divisão por origem cobre só parte dela.';
export const ORIGIN_TOTALS_NOTE =
  'A linha de origem não identificada soma os totais das chamadas sem divisão por origem, e não os passos; por isso a soma das colunas de origem pode diferir de Tokens.';
export const ORIGIN_NO_DATA_NOTE = 'Divisão por origem: ainda sem dados.';

/**
 * Since when the split by origin exists, said only when the period holds calls without it (RF-19): the date of the
 * first call that has it, or "ainda sem dados" when there is none. Platform calls and calls without usage never count.
 */
export function originSinceNote(since: string | null | undefined, unidentifiedCalls: number): string | null {
  if (unidentifiedCalls <= 0) return null;
  if (!since) return ORIGIN_NO_DATA_NOTE;
  return `Divisão por origem disponível desde ${new Date(since).toLocaleDateString('pt-BR')}.`;
}
