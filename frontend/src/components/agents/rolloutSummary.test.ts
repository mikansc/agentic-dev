import { describe, expect, it } from 'vitest';
import type { RolloutSummary } from '../../types/api';
import { activeRolloutSummary, rolloutNoteLines } from './rolloutSummary';

const summary: RolloutSummary = {
  rollout: '0063',
  version: 3,
  window: { days: 90, from: '2026-09-26T00:00:00+00:00', to: '2026-12-25T00:00:00+00:00' },
  previous_skills: [],
  previous_actions: [],
  filled: { actions: [], skills: [] },
  removed_forbidden: [],
  no_history: false,
};

describe('rolloutSummary', () => {
  it('is active only while the agent version equals the rollout version', () => {
    expect(activeRolloutSummary({ version: 3, rollout_summary: summary })).toBe(summary);
    expect(activeRolloutSummary({ version: 4, rollout_summary: summary })).toBeNull();
    expect(activeRolloutSummary({ version: 3, rollout_summary: null })).toBeNull();
    expect(activeRolloutSummary({ version: 3 })).toBeNull();
  });

  it('explains an agent without history and omits the forbidden line when nothing was removed', () => {
    const empty = rolloutNoteLines({ ...summary, no_history: true, previous_skills: ['x'] });
    expect(empty[0]).toContain('sem histórico detalhado');
    expect(empty).toContain('Skills anteriores: x.');
    expect(rolloutNoteLines(summary).some((line) => line.startsWith('Retiradas'))).toBe(false);
  });
});
