import { modelLabel, type Agent } from '../../types/api';
import { normalize } from '../../utils/text';

/** Fields the search looks at, compared one by one so a term never matches across two of them. */
const searchableFields = (agent: Agent): string[] => [
  agent.name,
  agent.description,
  modelLabel(agent.model),
  ...agent.skills,
];

/** In-memory, case- and accent-insensitive agent search. An empty term returns `agents` untouched. */
export function filterAgents(agents: Agent[], query: string): Agent[] {
  const needle = normalize(query.trim());
  if (needle === '') return agents;
  return agents.filter((agent) => searchableFields(agent).some((field) => normalize(field).includes(needle)));
}
