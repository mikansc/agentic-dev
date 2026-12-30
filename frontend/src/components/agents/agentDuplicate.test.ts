import { describe, expect, it } from 'vitest';
import { AGENT_NAME_MAX_LENGTH, DUPLICATE_SUFFIX, duplicateEffort, duplicateFallback, duplicateName, duplicateSelection } from './agentDuplicate';

describe('duplicateName', () => {
  it('appends the suffix to the original name', () => {
    expect(duplicateName('[downstream] Desenvolvedor')).toBe('[downstream] Desenvolvedor - duplicado');
  });

  it('trims the original name before appending the suffix', () => {
    expect(duplicateName('  Reviewer  ')).toBe(`Reviewer${DUPLICATE_SUFFIX}`);
  });

  it('shortens the original name so the suffix fits the 200-character limit', () => {
    const name = duplicateName('a'.repeat(AGENT_NAME_MAX_LENGTH));

    expect(name).toHaveLength(AGENT_NAME_MAX_LENGTH);
    expect(name).toBe(`${'a'.repeat(AGENT_NAME_MAX_LENGTH - DUPLICATE_SUFFIX.length)}${DUPLICATE_SUFFIX}`);
  });

  it('does not end the original part with a space before the suffix', () => {
    const name = duplicateName(`${'a'.repeat(AGENT_NAME_MAX_LENGTH - DUPLICATE_SUFFIX.length - 1)} b`);

    expect(name).toHaveLength(AGENT_NAME_MAX_LENGTH - 1);
    expect(name.endsWith(DUPLICATE_SUFFIX)).toBe(true);
  });
});

describe('duplicateEffort', () => {
  it('keeps the effort the copied model offers', () => {
    expect(duplicateEffort('high', ['low', 'medium', 'high'])).toBe('high');
  });

  it('drops an effort the copied model no longer offers', () => {
    expect(duplicateEffort('max', ['low', 'medium', 'high'])).toBeNull();
  });

  it('drops the effort when the model list is unknown or empty', () => {
    expect(duplicateEffort('high', undefined)).toBeNull();
    expect(duplicateEffort('high', [])).toBeNull();
  });

  it('keeps no effort when the original has none', () => {
    expect(duplicateEffort(null, ['low', 'high'])).toBeNull();
  });
});

describe('duplicateFallback', () => {
  it('copies the fallback model and the effort it still offers', () => {
    expect(duplicateFallback('fb-1', 'high', ['low', 'high'])).toEqual({
      fallback_model_id: 'fb-1',
      fallback_effort: 'high',
    });
  });

  it('copies the fallback model but drops an effort it no longer offers', () => {
    expect(duplicateFallback('fb-1', 'max', ['low', 'high'])).toEqual({
      fallback_model_id: 'fb-1',
      fallback_effort: null,
    });
  });

  it('drops the effort when the fallback model is unknown to the catalog', () => {
    expect(duplicateFallback('fb-1', 'high', undefined)).toEqual({ fallback_model_id: 'fb-1', fallback_effort: null });
  });

  it('copies no fallback effort when there is no fallback model', () => {
    expect(duplicateFallback(null, 'high', ['high'])).toEqual({ fallback_model_id: null, fallback_effort: null });
  });
});

describe('duplicateSelection', () => {
  it('copies the exact actions and skills and keeps a global agent global', () => {
    expect(
      duplicateSelection({
        actions: ['get_card', 'create_card'],
        declined_actions: ['update_card'],
        skills: ['code', 'git'],
        is_global: true,
        tags: [],
      }),
    ).toEqual({
      actions: ['get_card', 'create_card'],
      declined_actions: ['update_card'],
      skills: ['code', 'git'],
      is_global: true,
      tag_ids: [],
    });
  });

  it('keeps a local agent local and does not share the original lists', () => {
    const original = { actions: ['get_card'], declined_actions: ['list_epics'], skills: ['code'], is_global: false, tags: [] };
    const copy = duplicateSelection(original);

    copy.actions.push('list_epics');
    copy.declined_actions.push('get_epic');
    copy.skills.push('git');

    expect(copy.is_global).toBe(false);
    expect(original.actions).toEqual(['get_card']);
    expect(original.declined_actions).toEqual(['list_epics']);
    expect(original.skills).toEqual(['code']);
  });

  it('copies the tag ids of the original, in order, without sharing the list', () => {
    const tags = [
      { id: 't-1', name: 'alpha', color: 'teal' as const },
      { id: 't-2', name: 'beta', color: 'lime' as const },
    ];
    const original = { actions: [], declined_actions: [], skills: [], is_global: false, tags };
    const copy = duplicateSelection(original);

    expect(copy.tag_ids).toEqual(['t-1', 't-2']);
    copy.tag_ids.push('t-3');
    expect(original.tags.map((tag) => tag.id)).toEqual(['t-1', 't-2']);
  });
});
