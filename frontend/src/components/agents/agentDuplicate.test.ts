import { describe, expect, it } from 'vitest';
import { AGENT_NAME_MAX_LENGTH, DUPLICATE_SUFFIX, duplicateEffort, duplicateName } from './agentDuplicate';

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
