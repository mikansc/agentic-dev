import { ExternalLink } from 'lucide-react';
import { agentEditPath } from '../../routes/paths';
import { isUuid } from '../../utils/uuid';
import { Button, IconLink, SmartLink, Text, Tooltip } from '../ui';

export const AGENT_EDIT_UNAVAILABLE = 'Nenhum agente válido selecionado';

/** True quando `id` é um UUID de agente; descarta `null` e ids legados como `column:<key>` (D6). */
export function isLinkableAgentId(id: string | null | undefined): id is string {
  return typeof id === 'string' && isUuid(id);
}

interface Props {
  projectId: string;
  agentId: string | null | undefined;
  /** Nome do agente, usado no rótulo acessível e como texto da variante `inline`. */
  name?: string | null;
  variant: 'icon' | 'inline';
}

/**
 * Link real para a edição do agente (`?agent=<uuid>` em Propriedades → Agentes).
 * Sem UUID válido, `icon` vira um botão desabilitado com dica e `inline` vira texto simples.
 */
export function AgentEditLink({ projectId, agentId, name, variant }: Props) {
  const label = name ? `Editar agente ${name}` : 'Editar agente';

  if (!isLinkableAgentId(agentId)) {
    if (variant === 'inline') return <Text>{name ?? ''}</Text>;
    return (
      <Tooltip content={AGENT_EDIT_UNAVAILABLE} focusable={false}>
        <Button $variant="ghost" type="button" disabled aria-disabled="true" aria-label={label}>
          <ExternalLink size={14} />
        </Button>
      </Tooltip>
    );
  }

  const to = agentEditPath(projectId, agentId);
  if (variant === 'inline') {
    return (
      <SmartLink to={to} aria-label={label}>
        {name || 'Agente'}
      </SmartLink>
    );
  }
  return (
    <IconLink to={to} $tone="muted" aria-label={label} title={label}>
      <ExternalLink size={14} />
    </IconLink>
  );
}
