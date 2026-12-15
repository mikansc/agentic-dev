import { modelLabel, type Agent } from '../../types/api';
import { normalize } from '../../utils/text';

/** Fields the search looks at, compared one by one so a term never matches across two of them. */
const searchableFields = (agent: Agent): string[] => [
  agent.name,
  agent.description,
  modelLabel(agent.model),
  ...agent.skills,
];

export type AgentScopeFilter = 'all' | 'project' | 'global';

/**
 * In-memory, case- and accent-insensitive agent search combined with scope filtering.
 * Preserves the original API order and returns `agents` untouched when `query` is empty and `scope === 'all'`.
 */
export function filterAgents(agents: Agent[], query: string, scope: AgentScopeFilter = 'all'): Agent[] {
  const needle = normalize(query.trim());
  if (needle === '' && scope === 'all') return agents;
  return agents.filter((agent) => {
    if (scope === 'project' && agent.is_global) return false;
    if (scope === 'global' && !agent.is_global) return false;
    if (needle === '') return true;
    return searchableFields(agent).some((field) => normalize(field).includes(needle));
  });
}
