import styled from 'styled-components';
import type { CatalogModelUsage } from '../../types/api';

const List = styled.ul`
  margin: 0;
  padding-left: ${({ theme }) => theme.space(4)};
  font-size: 13px;
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

/** The agents of a model grouped by project, in the order of the API. */
export function ModelUsageList({ usages }: { usages: CatalogModelUsage[] }) {
  const projects = new Map<string, { name: string; agents: string[] }>();
  for (const { project_id, project_name, agent_name } of usages) {
    const project = projects.get(project_id);
    if (project) project.agents.push(agent_name);
    else projects.set(project_id, { name: project_name, agents: [agent_name] });
  }
  return (
    <List aria-label="Agentes afetados">
      {[...projects].map(([id, { name, agents }]) => (
        <li key={id}>
          <strong>{name}:</strong> {agents.join(', ')}
        </li>
      ))}
    </List>
  );
}
