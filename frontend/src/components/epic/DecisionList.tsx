import styled from 'styled-components';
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

/** The epic's current decisions, in order (read-only while a round is open; approval comes with US3). */
export function DecisionList({ epic }: { epic: Epic }) {
  return (
    <List aria-label="Decisões técnicas">
      {epic.decisions.map((decision) => (
        <DecisionRow key={decision.key} projectId={epic.project_id} epicId={epic.id} decision={decision} />
      ))}
    </List>
  );
}
