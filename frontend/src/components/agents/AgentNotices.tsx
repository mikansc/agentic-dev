import { Disclosure, Notice, Stack } from '../ui';
import type { ManifestWarning, ModelRef } from '../../types/api';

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

interface NoticeInput {
  agentName: string;
  model: ModelRef | null | undefined;
  fallbackModel: ModelRef | null | undefined;
  command: string | null | undefined;
  /** Skills que o runner não achou na última execução da versão atual; só o detalhe do agente as traz. */
  skillsNotFound?: string[];
  /** Alertas do manifesto de contexto (epic 04edd5a0, D20); a mensagem já traz causa e próximo passo. */
  manifestWarnings?: ManifestWarning[];
}

/**
 * Mensagens de aviso do agente, fonte única do modal e da listagem. Com comando só vale o aviso de comando:
 * ele substitui o modelo, as skills e os bloqueios.
 */
export function agentNoticeMessages({
  agentName,
  model,
  fallbackModel,
  command,
  skillsNotFound = [],
  manifestWarnings = [],
}: NoticeInput): string[] {
  const hasCommand = Boolean(command?.trim());
  const harness = !hasCommand && (outsideClaude(model) || outsideClaude(fallbackModel));
  const messages: string[] = [];
  if (hasCommand) messages.push(COMMAND_NOTICE);
  if (harness) messages.push(HARNESS_NOTICE);
  if (skillsNotFound.length > 0) messages.push(skillNotFoundNotice(agentName, skillsNotFound));
  for (const warning of manifestWarnings) messages.push(warning.message);
  return messages;
}

/** Avisos do agente num accordion fechado por padrão; sem avisos não renderiza nada. */
export function AgentNotices(props: NoticeInput) {
  const messages = agentNoticeMessages(props);
  if (messages.length === 0) return null;
  return (
    <Disclosure $variant="panel" $size="md" summary={`Avisos (${messages.length})`}>
      <Stack $gap={2}>
        {messages.map((message) => (
          <Notice key={message} $tone="warning">
            {message}
          </Notice>
        ))}
      </Stack>
    </Disclosure>
  );
}
