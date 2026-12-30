import { describe, expect, it } from 'vitest';
import { makeAgent } from '../../test/factories';
import { agentFormSnapshot, parseSkills } from './agentFormSnapshot';
import { defaultManifest } from './contextManifest';

const base = () => {
  const { name, description, model_id, prompt, command, can_write, effort, actions } = makeAgent();
  return {
    name,
    description,
    model_id,
    prompt,
    skills: [],
    actions,
    declined_actions: [] as string[],
    command,
    can_write,
    effort,
    fallback_model_id: null,
    fallback_effort: null,
    is_global: false,
    tag_ids: [],
  };
};

describe('agentFormSnapshot', () => {
  it('parses skills by splitting, trimming and dropping blanks', () => {
    expect(parseSkills(' a ,, b , ')).toEqual(['a', 'b']);
  });

  it('treats equivalent skills text as the same snapshot', () => {
    const m = defaultManifest();
    expect(agentFormSnapshot(base(), 'a, b', m)).toBe(agentFormSnapshot(base(), ' a ,b,', m));
  });

  it('differs when a field or the skills change', () => {
    const m = defaultManifest();
    const original = agentFormSnapshot(base(), 'a', m);
    expect(agentFormSnapshot({ ...base(), name: 'outro' }, 'a', m)).not.toBe(original);
    expect(agentFormSnapshot(base(), 'a, b', m)).not.toBe(original);
  });

  it('ignores the order of actions and declined actions', () => {
    const m = defaultManifest();
    const a = { ...base(), actions: ['get_card', 'list_epics'], declined_actions: ['create_card', 'update_card'] };
    const b = { ...base(), actions: ['list_epics', 'get_card'], declined_actions: ['update_card', 'create_card'] };
    expect(agentFormSnapshot(b, '', m)).toBe(agentFormSnapshot(a, '', m));
    expect(a.actions).toEqual(['get_card', 'list_epics']);
  });

  it('differs when only the declined actions change, or an action is swapped', () => {
    const m = defaultManifest();
    const a = { ...base(), actions: ['get_card'], declined_actions: ['create_card'] };
    const original = agentFormSnapshot(a, '', m);
    expect(agentFormSnapshot({ ...a, declined_actions: ['update_card'] }, '', m)).not.toBe(original);
    expect(agentFormSnapshot({ ...a, declined_actions: [] }, '', m)).not.toBe(original);
    expect(agentFormSnapshot({ ...a, actions: ['list_epics'] }, '', m)).not.toBe(original);
  });

  it('treats a missing is_global as false', () => {
    const m = defaultManifest();
    const { is_global: _omit, ...rest } = base();
    expect(agentFormSnapshot(rest, '', m)).toBe(agentFormSnapshot(base(), '', m));
  });
});
