import { Globe } from 'lucide-react';
import type { HTMLAttributes } from 'react';
import type { Agent } from '../../types/api';
import { Badge } from '../ui';

/** Formats an agent's `<option>` label, appending `(Global)` to disambiguate global agents from local homonyms. */
export function agentOptionLabel(agent: Pick<Agent, 'name' | 'is_global'>): string {
  return agent.is_global ? `${agent.name} (Global)` : agent.name;
}

/** Discrete badge identifying agents available globally across all projects. */
export function GlobalBadge(props: HTMLAttributes<HTMLSpanElement>) {
  return (
    <Badge $tone="info" $variant="subtle" title="Agente global reutilizável entre projetos" {...props}>
      <Globe size={11} aria-hidden="true" /> Global
    </Badge>
  );
}
