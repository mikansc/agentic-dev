import { normalize } from '../../utils/text';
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

/** Section names in pt-BR, as the editor window shows and searches them. */
export const READ_SECTION_LABEL: Record<ReadSection, string> = {
  card: 'Card',
  epic: 'Épico',
  scope: 'Escopo',
  handoff: 'Handoff',
};

/** Whether two lists hold the same names, ignoring order and repeats. */
export function sameActionSets(a: readonly string[], b: readonly string[]): boolean {
  const left = new Set(a);
  const right = new Set(b);
  return left.size === right.size && [...left].every((name) => right.has(name));
}

/** Operations the agent held when loaded that the form no longer holds; order and repeats do not matter (D10). */
export function removedActions(saved: readonly string[], current: readonly string[]): string[] {
  const kept = new Set(current);
  return [...new Set(saved)].filter((name) => !kept.has(name));
}

export interface GroupDraftInput {
  group: AgentActionGroup;
  /** The agent's operations before the edit. */
  actions: readonly string[];
  /** The agent's declined operations before the edit. */
  declined: readonly string[];
  /** Operations of the group the member left on in the window. */
  draft: ReadonlySet<string>;
  /** Operations of the group the member switched at least once: an explicit review (D8). */
  touched: ReadonlySet<string>;
  /** State of the group when the window opened; a group opened at `none` records every off operation as declined. */
  openedState: GroupState;
  catalog: AgentActionsCatalog;
}

/**
 * Lists after confirming the group's editor window (epic 94ba4cc2, D8). On operations leave `declined`; off ones
 * the member reviewed (or held before) enter it; new operations nobody touched stay in neither list and keep the
 * "Nova · desligada" mark; a group opened at 0/Y records all its off operations as declined. Other groups, and
 * operations outside the catalog, are kept; `actions` comes back in canonical order.
 */
export function applyGroupDraft({
  group,
  actions,
  declined,
  draft,
  touched,
  openedState,
  catalog,
}: GroupDraftInput): { actions: string[]; declined: string[] } {
  const own = new Set(group.actions);
  const nextActions = [...actions.filter((name) => !own.has(name)), ...group.actions.filter((name) => draft.has(name))];
  const nextDeclined = declined.filter((name) => !own.has(name));
  for (const name of group.actions) {
    if (draft.has(name)) continue;
    const reviewed = touched.has(name) || declined.includes(name) || actions.includes(name) || openedState === 'none';
    if (reviewed) nextDeclined.push(name);
  }
  return { actions: canonicalActions(catalog, nextActions), declined: nextDeclined };
}

/** What the editor window's quick filters keep. */
export type GroupActionFilter = 'all' | 'on' | 'off' | 'conflict' | 'new';

export interface GroupActionFilterInput {
  query: string;
  filter: GroupActionFilter;
  /** Operations currently on in the draft. */
  draft: ReadonlySet<string>;
  /** Operations marked "Nova · desligada" when the window opened. */
  added: readonly string[];
  reads: AgentActionsCatalog['reads'];
  excluded: readonly ReadSection[];
}

/**
 * The group's operations the window shows: the search matches the name and the labels of the sections it reads,
 * ignoring case and accents; the filter keeps all, on, off, on-with-conflict or new operations.
 */
export function filterGroupActions(names: readonly string[], input: GroupActionFilterInput): string[] {
  const query = normalize(input.query.trim());
  return names.filter((name) => {
    const sections = input.reads[name] ?? [];
    if (query && ![name, ...sections.map((section) => READ_SECTION_LABEL[section])].some((text) => normalize(text).includes(query))) {
      return false;
    }
    const on = input.draft.has(name);
    switch (input.filter) {
      case 'on':
        return on;
      case 'off':
        return !on;
      case 'conflict':
        return on && actionConflicts(name, input.reads, input.excluded).length > 0;
      case 'new':
        return input.added.includes(name);
      default:
        return true;
    }
  });
}
