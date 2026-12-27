import type { AgentActionGroup, AgentActionsCatalog } from '../../types/api';

/** How much of a group the agent's action list holds. */
export type GroupState = 'none' | 'partial' | 'all';

/** Whether `actions` holds none, part or all of the group's operations. */
export function groupState(group: AgentActionGroup, actions: readonly string[]): GroupState {
  const selected = group.actions.filter((name) => actions.includes(name)).length;
  if (selected === 0) return 'none';
  return selected === group.actions.length ? 'all' : 'partial';
}

/**
 * The list after (un)checking a whole group: checking adds the group's operations that are missing, unchecking
 * removes all of them. Operations of other groups, and unknown ones, keep their place (epic 1cc2aba3, D4).
 */
export function toggleGroup(group: AgentActionGroup, actions: readonly string[], checked: boolean): string[] {
  if (!checked) return actions.filter((name) => !group.actions.includes(name));
  return [...actions, ...group.actions.filter((name) => !actions.includes(name))];
}

/**
 * Operations the catalog added to a group the agent already holds in part: they show as new and off until the
 * member decides. A group the agent holds none of has no "new" operations, it is simply off (D6).
 */
export function newActions(group: AgentActionGroup, actions: readonly string[]): string[] {
  if (groupState(group, actions) !== 'partial') return [];
  return group.actions.filter((name) => !actions.includes(name));
}

/** Saved operations that no selectable group lists anymore (removed or now blocked); the save keeps them (D10). */
export function unknownActions(catalog: AgentActionsCatalog, actions: readonly string[]): string[] {
  const known = new Set(catalog.groups.flatMap((group) => group.actions));
  return actions.filter((name) => !known.has(name));
}
