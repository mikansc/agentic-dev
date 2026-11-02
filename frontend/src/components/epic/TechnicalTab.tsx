import styled from 'styled-components';
import { Muted, Panel } from '../../styles/ui';
import type { Epic, TechDecision } from '../../types/api';
import { Markdown } from '../common/Markdown';

const Decisions = styled.ol`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const Chips = styled.span`
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  span {
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 999px;
    border: 1px solid ${({ theme }) => theme.colors.border};
  }
`;

function DecisionItem({ decision }: { decision: TechDecision }) {
  const { current } = decision;
  return (
    <li id={decision.key} aria-label={`Decisão ${decision.key}`}>
      <strong>
        {decision.key} · {current.title}
      </strong>{' '}
      <Chips>
        {current.cross_cutting ? <span>Transversal</span> : current.requirement_refs.map((ref) => <span key={ref}>{ref}</span>)}
      </Chips>
      <Markdown>{current.description}</Markdown>
      <details>
        <summary>Trade-offs e impactos</summary>
        <Markdown>{`**Trade-offs**\n\n${current.tradeoffs}\n\n**Impactos**\n\n${current.impacts}`}</Markdown>
      </details>
      {current.adr && (
        <details>
          <summary>Ver ADR</summary>
          <Markdown>{current.adr}</Markdown>
        </details>
      )}
    </li>
  );
}

/**
 * The technical epic: architectural summary and decisions tied to the PRD's requirements (feature 029).
 * Refining it in a chat and approving it decision by decision come in the next increment (US2/US3); until
 * then the tab shows what the epic has, including the text migrated from the former delivery phases.
 */
export function TechnicalTab({ epic }: { epic: Epic }) {
  const empty = !epic.technical_summary && epic.decisions.length === 0;
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {empty ? (
        <Muted>
          Este épico ainda não tem épico técnico. O refinamento técnico (conversa com o agente técnico e aprovação
          decisão por decisão) chega na próxima etapa desta funcionalidade.
        </Muted>
      ) : (
        <>
          {epic.technical_summary && <Markdown>{epic.technical_summary}</Markdown>}
          {epic.decisions.length > 0 && (
            <Decisions aria-label="Decisões técnicas">
              {epic.decisions.map((decision) => (
                <DecisionItem key={decision.key} decision={decision} />
              ))}
            </Decisions>
          )}
        </>
      )}
    </Panel>
  );
}
