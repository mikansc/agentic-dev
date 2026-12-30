import type { AgentActionGroup, AgentActionsCatalog, ContextManifest, ReadSection } from '../../types/api';

/** How much of a group the agent's action list holds. */
export type GroupState = 'none' | 'partial' | 'all';

/** Whether `actions` holds none, part or all of the group's operations. */
export function groupState(group: AgentActionGroup, actions: readonly string[]): GroupState {
  const selected = group.actions.filter((name) => actions.includes(name)).length;
  if (selected === 0) return 'none';
  return selected === group.actions.length ? 'all' : 'partial';
}

/**
 * The agent's operations in canonical order: the catalog's order (group by group), then the operations the
 * catalog does not list, in the order they came. Duplicates collapse.
 */
export function canonicalActions(catalog: AgentActionsCatalog, actions: readonly string[]): string[] {
  const held = new Set(actions);
  const known = catalog.groups.flatMap((group) => group.actions).filter((name, index, all) => all.indexOf(name) === index);
  const knownSet = new Set(known);
  const rest = actions.filter((name, index) => !knownSet.has(name) && actions.indexOf(name) === index);
  return [...known.filter((name) => held.has(name)), ...rest];
}

/**
 * The list after (un)checking a whole group: checking adds the group's operations that are missing, unchecking
 * removes all of them. Operations of other groups, and unknown ones, are kept; the result is in canonical order.
 */
export function toggleGroup(
  group: AgentActionGroup,
  actions: readonly string[],
  checked: boolean,
  catalog: AgentActionsCatalog,
): string[] {
  const next = checked ? [...actions, ...group.actions] : actions.filter((name) => !group.actions.includes(name));
  return canonicalActions(catalog, next);
}

/**
 * Operations the catalog added to a group the agent already holds in part: they show as new and off until the
 * member decides. An operation the member switched off on purpose (`declined`) is not new. A group the agent
 * holds none of has no "new" operations, it is simply off (epic 94ba4cc2, D1, D6).
 */
export function newActions(
  group: AgentActionGroup,
  actions: readonly string[],
  declined: readonly string[] = [],
): string[] {
  if (groupState(group, actions) !== 'partial') return [];
  return group.actions.filter((name) => !actions.includes(name) && !declined.includes(name));
}

/**
 * Sections the manifest leaves out of the agent's context. Mirrors `_excluded_sections` in the backend's
 * `context_validation.py`: keep both in sync (epic 94ba4cc2, D4).
 */
export function excludedSections(manifest: ContextManifest): ReadSection[] {
  const { read } = manifest;
  const excluded: ReadSection[] = [];
  if (!read.card) excluded.push('card');
  if (!read.epic) excluded.push('epic');
  if (!read.scope) excluded.push('scope');
  if (read.default_fields.length === 0 && read.extras.length === 0) excluded.push('handoff');
  return excluded;
}

/** Sections the operation reads that the manifest excludes (`action_reads_excluded_section` in the backend). */
export function actionConflicts(
  name: string,
  reads: AgentActionsCatalog['reads'],
  excluded: readonly ReadSection[],
): ReadSection[] {
  return (reads[name] ?? []).filter((section) => excluded.includes(section));
}

/** An operation held by the agent that reads an excluded section. */
export interface ActionConflict {
  action: string;
  sections: ReadSection[];
}

/** Conflicts of the group's operations the agent holds; operations that are off never conflict (D4). */
export function groupActiveConflicts(
  group: AgentActionGroup,
  actions: readonly string[],
  reads: AgentActionsCatalog['reads'],
  excluded: readonly ReadSection[],
): ActionConflict[] {
  return group.actions
    .filter((name) => actions.includes(name))
    .map((name) => ({ action: name, sections: actionConflicts(name, reads, excluded) }))
    .filter((conflict) => conflict.sections.length > 0);
}

/** Saved operations that no selectable group lists anymore (removed or now blocked); the save keeps them (D10). */
export function unknownActions(catalog: AgentActionsCatalog, actions: readonly string[]): string[] {
  const known = new Set(catalog.groups.flatMap((group) => group.actions));
  return actions.filter((name) => !known.has(name));
}
