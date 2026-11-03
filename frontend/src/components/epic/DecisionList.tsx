import { useEffect } from 'react';
import styled from 'styled-components';
import type { DecisionDraft } from '../../hooks/useApprovalDraft';
import type { Epic } from '../../types/api';
import { DecisionRow } from './DecisionRow';

const List = styled.ol`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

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
    <List aria-label="Decisões técnicas">
      {epic.decisions.map((decision) => (
        <DecisionRow
          key={decision.key}
          projectId={epic.project_id}
          epicId={epic.id}
          decision={decision}
          lastRound={epic.last_round}
          choice={choiceOf?.(decision.key)}
          onChange={onChange ? (change) => onChange(decision.key, change) : undefined}
        />
      ))}
    </List>
  );
}
