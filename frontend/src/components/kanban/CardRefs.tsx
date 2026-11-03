import { Link, useInRouterContext } from 'react-router';
import styled from 'styled-components';
import { decisionPath } from '../../routes/paths';
import type { TaskCard } from '../../types/api';

const Refs = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12px;
`;

const Chip = styled.span`
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  a { color: ${({ theme }) => theme.colors.primary}; }
`;

const Label = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

function DecisionLink({ card, decision }: { card: TaskCard; decision: string }) {
  const inRouter = useInRouterContext();
  const href = decisionPath(card.project_id, card.epic_id!, decision);
  return inRouter ? <Link to={href}>{decision}</Link> : <a href={href}>{decision}</a>;
}

/**
 * What an epic card implements (feature 029, SC-002): the PRD requirements it serves and the technical
 * decisions, each linking to its row in the epic's Técnico tab.
 */
export function CardRefs({ card }: { card: TaskCard }) {
  const requirements = card.requirement_refs ?? [];
  const decisions = card.epic_id ? (card.decision_keys ?? []) : [];
  if (requirements.length === 0 && decisions.length === 0) return null;
  return (
    <Refs aria-label="Rastreabilidade">
      {requirements.length > 0 && <Label>Requisitos:</Label>}
      {requirements.map((ref) => (
        <Chip key={ref}>{ref}</Chip>
      ))}
      {decisions.length > 0 && <Label>Decisões:</Label>}
      {decisions.map((key) => (
        <Chip key={key}>
          <DecisionLink card={card} decision={key} />
        </Chip>
      ))}
    </Refs>
  );
}
