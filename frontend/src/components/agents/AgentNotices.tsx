import { Notice, Stack } from '../ui';
import type { ModelRef } from '../../types/api';

/** Avisos de registro que evitam a falsa sensação de restrição (epic 1cc2aba3, D11). */
export const HARNESS_NOTICE =
  'Este agente usa um modelo (principal ou fallback) fora do Claude: a seleção de ações e de skills não é aplicada, ' +
  'só os bloqueios fixos da plataforma valem.';

export const COMMAND_NOTICE =
  'Este agente usa um comando personalizado: a plataforma não controla as ações, as skills nem os bloqueios dele.';

/** Um modelo ausente conta como Claude (o padrão da CLI). */
function outsideClaude(model: ModelRef | null | undefined): boolean {
  return Boolean(model?.harness) && model?.harness !== 'claude';
}

export function skillNotFoundNotice(agentName: string, skills: string[]): string {
  const plural = skills.length > 1;
  return (
    `${plural ? 'As skills' : 'A skill'} ${skills.map((s) => `"${s}"`).join(', ')} do agente "${agentName}" ` +
    `não ${plural ? 'foram encontradas' : 'foi encontrada'} na última execução desta versão e ` +
    `${plural ? 'foram ignoradas' : 'foi ignorada'}.`
  );
}

interface Props {
  agentName: string;
  model: ModelRef | null | undefined;
  fallbackModel: ModelRef | null | undefined;
  command: string | null | undefined;
  /** Skills que o runner não achou na última execução da versão atual; só o detalhe do agente as traz. */
  skillsNotFound?: string[];
}

/** Com comando só vale o aviso de comando: ele substitui o modelo, as skills e os bloqueios. */
export function AgentNotices({ agentName, model, fallbackModel, command, skillsNotFound = [] }: Props) {
  const hasCommand = Boolean(command?.trim());
  const harness = !hasCommand && (outsideClaude(model) || outsideClaude(fallbackModel));
  if (!hasCommand && !harness && skillsNotFound.length === 0) return null;
  return (
    <Stack $gap={2}>
      {hasCommand && (
        <Notice $tone="warning" role="status">
          {COMMAND_NOTICE}
        </Notice>
      )}
      {harness && (
        <Notice $tone="warning" role="status">
          {HARNESS_NOTICE}
        </Notice>
      )}
      {skillsNotFound.length > 0 && (
        <Notice $tone="warning" role="status">
          {skillNotFoundNotice(agentName, skillsNotFound)}
        </Notice>
      )}
    </Stack>
  );
}
