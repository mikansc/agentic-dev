import { Link, useInRouterContext } from 'react-router';
import { decisionPath } from '../../routes/paths';
import type { TaskCard } from '../../types/api';
import { Badge, Muted, Row } from '../ui';

function DecisionLink({ card, decision }: { card: TaskCard; decision: string }) {
  const inRouter = useInRouterContext();
  const href = decisionPath(card.project_id, card.epic_id!, decision);
  return inRouter ? <Link to={href}>{decision}</Link> : <a href={href}>{decision}</a>;
}

/**
 * What an epic card implements (feature 029, SC-002): the PRD requirements it serves and the technical
 * decisions, each linking to its row in the epic's Técnico tab. A decision removed from the epic stays as
 * history, with the **removida** seal and no link (AD-510).
 */
export function CardRefs({ card, removedDecisionKeys = [] }: { card: TaskCard; removedDecisionKeys?: string[] }) {
  const requirements = card.requirement_refs ?? [];
  const decisions = card.epic_id ? (card.decision_keys ?? []) : [];
  if (requirements.length === 0 && decisions.length === 0) return null;
  return (
    <Row role="group" aria-label="Rastreabilidade" $gap={2} $align="center">
      {requirements.length > 0 && <Muted>Requisitos:</Muted>}
      {requirements.map((ref) => (
        <Badge key={ref} $variant="outline">{ref}</Badge>
      ))}
      {decisions.length > 0 && <Muted>Decisões:</Muted>}
      {decisions.map((key) =>
        removedDecisionKeys.includes(key) ? (
          <Badge key={key} $variant="outline" $tone="neutral">
            {key} <span>removida</span>
          </Badge>
        ) : (
          <Badge key={key} $variant="outline">
            <DecisionLink card={card} decision={key} />
          </Badge>
        ),
      )}
    </Row>
  );
}
