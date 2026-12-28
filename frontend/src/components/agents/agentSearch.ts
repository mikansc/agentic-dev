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
export type AgentTagMode = 'and' | 'or';

export interface AgentTagFilter {
  tagIds?: readonly string[];
  mode?: AgentTagMode;
  untagged?: boolean;
}

/**
 * In-memory, case- and accent-insensitive agent search combined (AND) with scope and tag filtering.
 * Tag names are intentionally excluded from `query`.
 * Preserves the original API order and returns `agents` untouched when no filter is active.
 */
export function filterAgents(
  agents: Agent[],
  query: string,
  scope: AgentScopeFilter = 'all',
  tagFilter?: AgentTagFilter,
): Agent[] {
  const needle = normalize(query.trim());
  const untagged = tagFilter?.untagged === true;
  const tagIds = untagged ? [] : (tagFilter?.tagIds ?? []);
  const mode = tagFilter?.mode ?? 'and';
  const hasTagFilter = untagged || tagIds.length > 0;

  if (needle === '' && scope === 'all' && !hasTagFilter) return agents;

  return agents.filter((agent) => {
    if (scope === 'project' && agent.is_global) return false;
    if (scope === 'global' && !agent.is_global) return false;
    if (untagged && agent.tags.length > 0) return false;
    if (!untagged && tagIds.length > 0) {
      const ids = new Set(agent.tags.map((tag) => tag.id));
      const matches = mode === 'or' ? tagIds.some((id) => ids.has(id)) : tagIds.every((id) => ids.has(id));
      if (!matches) return false;
    }
    if (needle === '') return true;
    return searchableFields(agent).some((field) => normalize(field).includes(needle));
  });
}
