import type { CatalogModelUsage } from '../../types/api';
import { BulletList, Text } from '../ui';

/**
 * The agents of a model grouped by project (or Globais when project_id is null), in the order of the API.
 * Agents that use the model as their fallback carry a "(fallback)" suffix (epic f80aaa16, D6).
 */
export function ModelUsageList({ usages }: { usages: CatalogModelUsage[] }) {
  const projects = new Map<string | null, { name: string; agents: string[] }>();
  for (const { project_id, project_name, agent_name, role } of usages) {
    const label = role === 'fallback' ? `${agent_name} (fallback)` : agent_name;
    const project = projects.get(project_id);
    if (project) project.agents.push(label);
    else projects.set(project_id, { name: project_id === null ? 'Globais' : (project_name ?? ''), agents: [label] });
  }
  return (
    <BulletList $gap={1} aria-label="Agentes afetados">
      {[...projects].map(([id, { name, agents }]) => (
        <Text as="li" key={id ?? 'global'}>
          <Text $weight={600}>{name}:</Text> {agents.join(', ')}
        </Text>
      ))}
    </BulletList>
  );
}
