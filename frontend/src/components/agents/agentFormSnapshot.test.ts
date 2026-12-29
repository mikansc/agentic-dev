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

  it('treats a missing is_global as false', () => {
    const m = defaultManifest();
    const { is_global: _omit, ...rest } = base();
    expect(agentFormSnapshot(rest, '', m)).toBe(agentFormSnapshot(base(), '', m));
  });
});
