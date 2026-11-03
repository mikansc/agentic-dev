import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Muted } from '../../styles/ui';
import type { TechDecision, TechDecisionVersion } from '../../types/api';
import { Markdown } from '../common/Markdown';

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

interface Props {
  projectId: string;
  epicId: string;
  decision: TechDecision;
}

/**
 * One technical decision, read-only (feature 029): key, title, the requirements it serves, and its details,
 * ADR and history behind disclosures. `#D<n>` anchors to it (links from the Kanban cards).
 */
export function DecisionRow({ projectId, epicId, decision }: Props) {
  const { current } = decision;
  const [historyOpen, setHistoryOpen] = useState(false);
  return (
    <Item id={decision.key} aria-label={`Decisão ${decision.key}`}>
      <Title>
        <Key>{decision.key}</Key>
        <strong>{current.title}</strong>
        <RequirementChips version={current} />
      </Title>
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
