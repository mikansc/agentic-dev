import { describe, expect, it } from 'vitest';
import type { AgentActionGroup, AgentActionsCatalog } from '../../types/api';
import { defaultManifest } from './contextManifest';
import {
  actionConflicts,
  applyGroupDraft,
  filterGroupActions,
  sameActionSets,
  canonicalActions,
  excludedSections,
  groupActiveConflicts,
  groupState,
  newActions,
  removedActions,
  toggleGroup,
  unknownActions,
} from './agentActionGroups';

const cards: AgentActionGroup = { id: 'cards', label: 'Cards', actions: ['create_card', 'update_card', 'archive_card'] };
const consulta: AgentActionGroup = { id: 'consulta', label: 'Consulta', actions: ['get_card', 'list_epics'] };
const catalog: AgentActionsCatalog = {
  groups: [consulta, cards],
  blocked: [{ name: 'delete_card', reason: 'irreversivel' }],
  reasons: [{ id: 'irreversivel', label: 'Irreversível' }],
  reads: { get_card: ['card'], list_epics: ['epic'], update_card: ['card', 'handoff'] },
};

describe('groupState', () => {
  it('is none, partial or all by how many operations the list holds', () => {
    expect(groupState(cards, [])).toBe('none');
    expect(groupState(cards, ['get_card'])).toBe('none');
    expect(groupState(cards, ['create_card'])).toBe('partial');
    expect(groupState(cards, ['archive_card', 'update_card', 'create_card'])).toBe('all');
  });
});

describe('toggleGroup', () => {
  it('checking adds only the missing operations of the group, keeping the rest', () => {
    expect(toggleGroup(cards, ['get_card', 'update_card'], true, catalog)).toEqual([
      'get_card',
      'create_card',
      'update_card',
      'archive_card',
    ]);
  });

  it('keeps the canonical order whatever order the agent held, with unknown operations last', () => {
    expect(toggleGroup(consulta, ['old_tool', 'archive_card', 'create_card'], true, catalog)).toEqual([
      'get_card',
      'list_epics',
      'create_card',
      'archive_card',
      'old_tool',
    ]);
  });

  it('unchecking removes the group and keeps other groups and unknown operations', () => {
    expect(toggleGroup(cards, ['get_card', 'create_card', 'old_tool', 'update_card'], false, catalog)).toEqual([
      'get_card',
      'old_tool',
    ]);
  });
});

describe('newActions', () => {
  it('lists the operations missing from a partially held group', () => {
    expect(newActions(cards, ['create_card'])).toEqual(['update_card', 'archive_card']);
  });

  it('is empty for a group held in full or not at all', () => {
    expect(newActions(cards, [])).toEqual([]);
    expect(newActions(cards, cards.actions)).toEqual([]);
  });

  it('does not list an operation the member declined', () => {
    expect(newActions(cards, ['create_card'], ['archive_card'])).toEqual(['update_card']);
  });

  it('is not affected by the order of the declined list', () => {
    expect(newActions(cards, ['create_card'], ['update_card', 'archive_card'])).toEqual([]);
  });
});

describe('canonicalActions', () => {
  it('orders by the catalog, puts unknown operations last and drops duplicates', () => {
    expect(canonicalActions(catalog, ['x_tool', 'archive_card', 'get_card', 'x_tool'])).toEqual([
      'get_card',
      'archive_card',
      'x_tool',
    ]);
  });
});

describe('excludedSections', () => {
  const manifest = (read: Partial<ReturnType<typeof defaultManifest>['read']>) => {
    const base = defaultManifest();
    return { ...base, read: { ...base.read, ...read } };
  };

  it('is empty when the manifest reads card, epic, scope and a handoff field', () => {
    expect(excludedSections(manifest({ card: true, epic: true, scope: true, default_fields: ['summary'] }))).toEqual([]);
  });

  it('excludes each section the manifest switches off', () => {
    expect(excludedSections(manifest({ card: false, epic: true, scope: true, default_fields: ['summary'] }))).toEqual(['card']);
    expect(excludedSections(manifest({ card: true, epic: false, scope: true, default_fields: ['summary'] }))).toEqual(['epic']);
    expect(excludedSections(manifest({ card: true, epic: true, scope: false, default_fields: ['summary'] }))).toEqual(['scope']);
  });

  it('excludes the handoff only when there are no default fields and no extras', () => {
    const base = { card: true, epic: true, scope: true };
    expect(excludedSections(manifest({ ...base, default_fields: [], extras: [] }))).toEqual(['handoff']);
    expect(excludedSections(manifest({ ...base, default_fields: [], extras: ['plan'] }))).toEqual([]);
    expect(excludedSections(manifest({ ...base, default_fields: ['summary'], extras: [] }))).toEqual([]);
  });
});

describe('actionConflicts', () => {
  it('mirrors action_reads_excluded_section: reads of an excluded section conflict', () => {
    expect(actionConflicts('get_card', catalog.reads, ['card'])).toEqual(['card']);
    expect(actionConflicts('update_card', catalog.reads, ['handoff', 'card'])).toEqual(['card', 'handoff']);
    expect(actionConflicts('get_card', catalog.reads, ['epic'])).toEqual([]);
    expect(actionConflicts('get_card', catalog.reads, [])).toEqual([]);
  });

  it('never conflicts for an operation that reads nothing', () => {
    expect(actionConflicts('archive_card', catalog.reads, ['card', 'epic', 'scope', 'handoff'])).toEqual([]);
  });

  it('matches the backend scenario: card excluded with get_card and get_epic held', () => {
    expect(actionConflicts('get_card', { get_card: ['card'], get_epic: ['epic'] }, ['card'])).toEqual(['card']);
    expect(actionConflicts('get_epic', { get_card: ['card'], get_epic: ['epic'] }, ['card'])).toEqual([]);
  });
});

describe('groupActiveConflicts', () => {
  it('counts only the operations the agent holds', () => {
    expect(groupActiveConflicts(cards, ['update_card'], catalog.reads, ['card'])).toEqual([
      { action: 'update_card', sections: ['card'] },
    ]);
    expect(groupActiveConflicts(cards, [], catalog.reads, ['card'])).toEqual([]);
    expect(groupActiveConflicts(cards, ['create_card'], catalog.reads, ['card'])).toEqual([]);
  });

  it('is empty when nothing is excluded', () => {
    expect(groupActiveConflicts(cards, cards.actions, catalog.reads, [])).toEqual([]);
  });
});

describe('unknownActions', () => {
  it('lists saved operations outside every group, including blocked ones', () => {
    expect(unknownActions(catalog, ['get_card', 'removed_tool', 'delete_card'])).toEqual(['removed_tool', 'delete_card']);
  });
});

describe('applyGroupDraft', () => {
  const run = (over: Partial<Parameters<typeof applyGroupDraft>[0]>) =>
    applyGroupDraft({
      group: cards,
      actions: [],
      declined: [],
      draft: new Set(),
      touched: new Set(),
      openedState: 'partial',
      catalog,
      ...over,
    });

  it('takes an operation that is on out of declined', () => {
    const result = run({ actions: ['create_card'], declined: ['update_card'], draft: new Set(['create_card', 'update_card']), touched: new Set(['update_card']) });
    expect(result).toEqual({ actions: ['create_card', 'update_card'], declined: [] });
  });

  it('declines an off operation the member reviewed', () => {
    const result = run({ actions: ['create_card', 'update_card'], draft: new Set(['create_card']), touched: new Set(['update_card']) });
    expect(result).toEqual({ actions: ['create_card'], declined: ['update_card'] });
  });

  it('keeps an untouched new operation in neither list', () => {
    const result = run({ actions: ['create_card'], draft: new Set(['create_card']) });
    expect(result).toEqual({ actions: ['create_card'], declined: [] });
  });

  it('keeps a declined operation declined while it stays off', () => {
    const result = run({ actions: ['create_card'], declined: ['update_card'], draft: new Set(['create_card']) });
    expect(result.declined).toEqual(['update_card']);
  });

  it('records every off operation as declined when the group was opened at none', () => {
    const result = run({ openedState: 'none', draft: new Set(['create_card']), touched: new Set(['create_card']) });
    expect(result).toEqual({ actions: ['create_card'], declined: ['update_card', 'archive_card'] });
  });

  it('leaves other groups, unknown operations and their declined ones alone, in canonical order', () => {
    const result = run({
      actions: ['removed_tool', 'get_card'],
      declined: ['list_epics'],
      draft: new Set(['update_card']),
      touched: new Set(['update_card']),
      openedState: 'none',
    });
    expect(result.actions).toEqual(['get_card', 'update_card', 'removed_tool']);
    expect(result.declined).toEqual(['list_epics', 'create_card', 'archive_card']);
  });
});

describe('sameActionSets', () => {
  it('ignores order and repeats but not content', () => {
    expect(sameActionSets(['a', 'b'], ['b', 'a', 'a'])).toBe(true);
    expect(sameActionSets(['a'], ['a', 'b'])).toBe(false);
    expect(sameActionSets(['a', 'b'], ['a', 'c'])).toBe(false);
  });
});

describe('filterGroupActions', () => {
  const base = {
    query: '',
    filter: 'all' as const,
    draft: new Set(['get_card']),
    added: ['list_epics'],
    reads: catalog.reads,
    excluded: ['card' as const],
  };

  it('searches the name and the section labels without case or accents', () => {
    expect(filterGroupActions(consulta.actions, { ...base, query: 'LIST' })).toEqual(['list_epics']);
    expect(filterGroupActions(consulta.actions, { ...base, query: 'epico' })).toEqual(['list_epics']);
    expect(filterGroupActions(consulta.actions, { ...base, query: 'xyz' })).toEqual([]);
  });

  it('filters by on, off, active conflict and new', () => {
    expect(filterGroupActions(consulta.actions, { ...base, filter: 'on' })).toEqual(['get_card']);
    expect(filterGroupActions(consulta.actions, { ...base, filter: 'off' })).toEqual(['list_epics']);
    expect(filterGroupActions(consulta.actions, { ...base, filter: 'conflict' })).toEqual(['get_card']);
    expect(filterGroupActions(consulta.actions, { ...base, filter: 'new' })).toEqual(['list_epics']);
  });
});

describe('removedActions', () => {
  it('lists what was saved and is gone, ignoring order and repeats', () => {
    expect(removedActions(['get_card', 'move_card', 'get_card'], ['move_card'])).toEqual(['get_card']);
  });

  it('is empty when nothing left, when only adding and when a removed action is switched back on', () => {
    expect(removedActions(['get_card'], ['move_card', 'get_card'])).toEqual([]);
    expect(removedActions([], ['get_card'])).toEqual([]);
    expect(removedActions(['get_card', 'move_card'], ['move_card', 'get_card'])).toEqual([]);
  });
});
