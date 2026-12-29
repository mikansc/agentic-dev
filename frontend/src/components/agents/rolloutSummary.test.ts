import { describe, expect, it } from 'vitest';
import type { ActionsRolloutSummary, ManifestRolloutSummary } from '../../types/api';
import { activeRolloutSummary, rolloutNoteLines } from './rolloutSummary';

const summary: ActionsRolloutSummary = {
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

  it('describes the manifest rollout: what the agent reads, delivers and the copies made', () => {
    const manifest: ManifestRolloutSummary = {
      rollout: '0068',
      version: 5,
      kind: 'converted',
      manifest: {
        schema_version: 1,
        read: { card: true, epic: false, scope: false, source: 'previous_step', default_fields: ['summary'], extras: [] },
        produce: { default_fields: ['summary', 'risks'], extras: [] },
      },
      uses: [],
      previous_summary: summary,
      clones: [{ id: 'c1', name: 'Dev — Quadro A / review', board: 'Quadro A', column: 'review' }],
    };
    const lines = rolloutNoteLines(manifest);
    expect(lines[0]).toBe('Virada para a v5: manifesto de contexto gerado a partir da configuração anterior.');
    expect(lines[1]).toBe('Lê: card, handoff (passo anterior). Entrega: summary, risks.');
    expect(lines).toContain('Cópia criada: "Dev — Quadro A / review" (Quadro A / review).');
    expect(activeRolloutSummary({ version: 5, rollout_summary: manifest })).toBe(manifest);
    expect(activeRolloutSummary({ version: 6, rollout_summary: manifest })).toBeNull();
  });
});
