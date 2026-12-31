import { useEffect } from 'react';
import type { DecisionDraft } from '../../hooks/useApprovalDraft';
import type { Epic } from '../../types/api';
import { PlainList } from '../ui';
import { DecisionRow } from './DecisionRow';

interface Props {
  epic: Epic;
  /** The Aprovado / Revisar choices; without them the list is read-only (while a round is open). */
  choiceOf?: (key: string) => DecisionDraft;
  onChange?: (key: string, change: Partial<DecisionDraft>) => void;
}

/** The epic's current decisions, in order. */
export function DecisionList({ epic, choiceOf, onChange }: Props) {
  // Links from the Kanban cards land on `#D<n>`: bring that decision into view once the list renders.
  const hasDecisions = epic.decisions.length > 0;
  useEffect(() => {
    const key = window.location.hash.slice(1);
    if (hasDecisions && /^D\d+$/.test(key)) document.getElementById(key)?.scrollIntoView?.({ block: 'start' });
  }, [hasDecisions]);
  return (
    <PlainList as="ol" aria-label="Decisões técnicas" $gap={3}>
      {epic.decisions.map((decision) => (
        <DecisionRow
          key={decision.key}
          projectId={epic.project_id}
          epicId={epic.id}
          decision={decision}
          lastRound={epic.last_round}
          approved={epic.approved_revision !== null}
          choice={choiceOf?.(decision.key)}
          onChange={onChange ? (change) => onChange(decision.key, change) : undefined}
        />
      ))}
    </PlainList>
  );
}
