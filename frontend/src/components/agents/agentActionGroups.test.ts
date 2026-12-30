import { describe, expect, it } from 'vitest';
import type { AgentActionGroup, AgentActionsCatalog } from '../../types/api';
import { groupState, newActions, toggleGroup, unknownActions } from './agentActionGroups';

const cards: AgentActionGroup = { id: 'cards', label: 'Cards', actions: ['create_card', 'update_card', 'archive_card'] };
const consulta: AgentActionGroup = { id: 'consulta', label: 'Consulta', actions: ['get_card', 'list_epics'] };
const catalog: AgentActionsCatalog = {
  groups: [consulta, cards],
  blocked: [{ name: 'delete_card', reason: 'irreversivel' }],
  reasons: [{ id: 'irreversivel', label: 'Irreversível' }],
  reads: {},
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
    expect(toggleGroup(cards, ['get_card', 'update_card'], true)).toEqual([
      'get_card',
      'update_card',
      'create_card',
      'archive_card',
    ]);
  });

  it('unchecking removes the group and keeps other groups and unknown operations', () => {
    expect(toggleGroup(cards, ['get_card', 'create_card', 'old_tool', 'update_card'], false)).toEqual([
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
});

describe('unknownActions', () => {
  it('lists saved operations outside every group, including blocked ones', () => {
    expect(unknownActions(catalog, ['get_card', 'removed_tool', 'delete_card'])).toEqual(['removed_tool', 'delete_card']);
  });
});
