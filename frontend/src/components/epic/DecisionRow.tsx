import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { DecisionDraft } from '../../hooks/useApprovalDraft';
import { ErrorText, Label, Muted, TextArea } from '../../styles/ui';
import type { TechDecision, TechDecisionVersion, TechRound } from '../../types/api';
import { Markdown } from '../common/Markdown';
import { DecisionDiff } from './DecisionDiff';

const Item = styled.li`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  scroll-margin-top: 80px;
  &:target { border-color: ${({ theme }) => theme.colors.primary}; }
  summary { cursor: pointer; font-size: 13px; color: ${({ theme }) => theme.colors.textMuted}; }
`;

const Title = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
`;

const Key = styled.span`
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Chips = styled.span`
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
`;

const Chip = styled.span`
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px solid ${({ theme }) => theme.colors.border};
`;

const Versions = styled.ol`
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 13px;
`;

/** The requirements a version serves, or "Transversal". */
export function RequirementChips({ version }: { version: TechDecisionVersion }) {
  return (
    <Chips aria-label="Requisitos">
      {version.cross_cutting ? <Chip>Transversal</Chip> : version.requirement_refs.map((ref) => <Chip key={ref}>{ref}</Chip>)}
    </Chips>
  );
}

function VersionHistory({ projectId, epicId, decision }: { projectId: string; epicId: string; decision: TechDecision }) {
  const versions = useQuery({
    queryKey: queryKeys.decisionVersions(projectId, epicId, decision.key),
    queryFn: () => api.getDecisionVersions(projectId, epicId, decision.key),
  });
  if (versions.error) return <ErrorText>{errorMessage(versions.error)}</ErrorText>;
  if (!versions.data) return <Muted>Carregando…</Muted>;
  return (
    <Versions reversed aria-label={`Versões de ${decision.key}`}>
      {[...versions.data].reverse().map((v) => (
        <li key={v.version} value={v.version}>
          <strong>
            v{v.version} · {v.title}
          </strong>{' '}
          <Muted>{new Date(v.created_at).toLocaleString('pt-BR')}</Muted>
          <Markdown>{v.description}</Markdown>
        </li>
      ))}
    </Versions>
  );
}

const Segmented = styled.div`
  display: inline-flex;
  margin-left: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  overflow: hidden;
`;

const Segment = styled.button<{ $on: boolean; $tone: 'success' | 'warning' }>`
  border: 0;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  background: ${({ $on, $tone, theme }) => ($on ? theme.colors[$tone] : 'transparent')};
  color: ${({ $on, theme }) => ($on ? theme.colors.bg : theme.colors.textMuted)};
  & + & { border-left: 1px solid ${({ theme }) => theme.colors.border}; }
`;

const Badge = styled.span<{ $tone: 'warning' | 'primary' }>`
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  color: ${({ $tone, theme }) => theme.colors[$tone]};
  border: 1px solid ${({ $tone, theme }) => theme.colors[$tone]};
`;

const LinkButton = styled.button`
  align-self: flex-start;
  border: 0;
  padding: 0;
  background: none;
  cursor: pointer;
  font-size: 13px;
  color: ${({ theme }) => theme.colors.primary};
`;

interface Props {
  projectId: string;
  epicId: string;
  decision: TechDecision;
  /** The last closed round: what it changed gets a badge and a diff. */
  lastRound?: TechRound | null;
  /** Aprovado / Revisar choice; the row is read-only without `onChange`. */
  choice?: DecisionDraft;
  onChange?: (change: Partial<DecisionDraft>) => void;
}

/**
 * One technical decision (feature 029): key, title, the requirements it serves, and its details, ADR and
 * history behind disclosures. `#D<n>` anchors to it (links from the Kanban cards). With `onChange`, it also
 * takes the user's Aprovado / Revisar choice and the comment of a review (FR-013, FR-014).
 */
export function DecisionRow({ projectId, epicId, decision, lastRound, choice, onChange }: Props) {
  const { current, previous } = decision;
  const [historyOpen, setHistoryOpen] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const changedOutside = lastRound != null && decision.changed_in_round_seq === lastRound.seq;
  const changedInLast = lastRound != null && previous != null && current.round_id === lastRound.id;
  const reviewing = choice?.state === 'review';
  return (
    <Item id={decision.key} aria-label={`Decisão ${decision.key}`}>
      <Title>
        <Key>{decision.key}</Key>
        <strong>{current.title}</strong>
        <RequirementChips version={current} />
        {changedOutside && <Badge $tone="warning">alterada nesta rodada</Badge>}
        {!changedOutside && changedInLast && <Badge $tone="primary">revisada nesta rodada</Badge>}
        {decision.review_state === 'review' && <Badge $tone="warning">em revisão</Badge>}
        {onChange && (
          <Segmented role="radiogroup" aria-label={`Escolha para ${decision.key}`}>
            <Segment
              type="button"
              role="radio"
              aria-checked={!reviewing}
              $on={!reviewing}
              $tone="success"
              onClick={() => onChange({ state: 'approved' })}
            >
              Aprovado
            </Segment>
            <Segment
              type="button"
              role="radio"
              aria-checked={reviewing}
              $on={reviewing}
              $tone="warning"
              onClick={() => onChange({ state: 'review' })}
            >
              Revisar
            </Segment>
          </Segmented>
        )}
      </Title>
      {decision.review_state === 'review' && decision.review_comment && (
        <Muted>Comentário da revisão: {decision.review_comment}</Muted>
      )}
      {onChange && reviewing && (
        <Label>
          O que te incomoda? (opcional)
          <TextArea rows={3} value={choice?.comment ?? ''} onChange={(e) => onChange({ comment: e.target.value })} />
        </Label>
      )}
      <Markdown>{current.description}</Markdown>
      {changedInLast && previous && (
        <>
          <LinkButton type="button" onClick={() => setShowDiff((v) => !v)} aria-expanded={showDiff}>
            {showDiff ? 'Ocultar diferenças' : 'Ver diferenças'}
          </LinkButton>
          {showDiff && <DecisionDiff previous={previous} current={current} />}
        </>
      )}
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
      {decision.versions_count > 1 && (
        <details onToggle={(e) => setHistoryOpen(e.currentTarget.open)}>
          <summary>Histórico ({decision.versions_count} versões)</summary>
          {/* Fetched only once opened: a closed <details> still renders its children. */}
          {historyOpen && <VersionHistory projectId={projectId} epicId={epicId} decision={decision} />}
        </details>
      )}
    </Item>
  );
}
