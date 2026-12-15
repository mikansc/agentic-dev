import { Globe } from 'lucide-react';
import type { HTMLAttributes } from 'react';
import { Badge } from '../ui';

/** Discrete badge identifying agents available globally across all projects. */
export function GlobalBadge(props: HTMLAttributes<HTMLSpanElement>) {
  return (
    <Badge $tone="info" $variant="subtle" title="Agente global reutilizável entre projetos" {...props}>
      <Globe size={11} aria-hidden="true" /> Global
    </Badge>
  );
}
