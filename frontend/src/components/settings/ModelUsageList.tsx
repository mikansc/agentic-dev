import type { CatalogModelUsage } from '../../types/api';
import { BulletList, Text } from '../ui';

/** The agents of a model grouped by project (or Globais when project_id is null), in the order of the API. */
export function ModelUsageList({ usages }: { usages: CatalogModelUsage[] }) {
  const projects = new Map<string | null, { name: string; agents: string[] }>();
  for (const { project_id, project_name, agent_name } of usages) {
    const project = projects.get(project_id);
    if (project) project.agents.push(agent_name);
    else projects.set(project_id, { name: project_id === null ? 'Globais' : (project_name ?? ''), agents: [agent_name] });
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
