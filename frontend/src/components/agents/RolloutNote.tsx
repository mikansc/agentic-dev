import type { Agent } from '../../types/api';
import { Notice } from '../ui';
import { activeRolloutSummary, rolloutNoteLines } from './rolloutSummary';

/** Note with the rollout summary of an agent, shown while its version is the rollout's (epic 1cc2aba3, D9). */
export function RolloutNote({ agent }: { agent: Pick<Agent, 'version' | 'rollout_summary'> }) {
  const summary = activeRolloutSummary(agent);
  if (!summary) return null;
  return (
    <Notice $tone="info" role="status" data-testid="rollout-note">
      <div>
        {rolloutNoteLines(summary).map((line) => (
          <div key={line}>{line}</div>
        ))}
      </div>
    </Notice>
  );
}
