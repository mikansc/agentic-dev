import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { DecisionDraft } from '../../hooks/useApprovalDraft';
import {
  Badge,
  Button,
  Disclosure,
  ErrorText,
  InsetCard,
  Label,
  Markdown,
  Muted,
  PlainList,
  ResetButton,
  Row,
  SegmentedControl,
  Text,
  TextArea,
} from '../ui';
import type { TechDecision, TechDecisionVersion, TechRound } from '../../types/api';
import { DecisionDiff } from './DecisionDiff';
import { RepositoryChips } from './RepositoryChips';

const DecisionCard = styled(InsetCard)`
  scroll-margin-top: 80px;
`;

const DecisionControl = styled(SegmentedControl)`
  margin-left: auto;
`;

/** The requirements a version serves, or "Transversal". */
export function RequirementChips({ version }: { version: TechDecisionVersion }) {
  return (
    <Row as="span" $gap={1} role="group" aria-label="Requisitos">
      {version.cross_cutting ? (
        <Badge $variant="outline">Transversal</Badge>
      ) : (
        version.requirement_refs.map((ref) => (
          <Badge key={ref} $variant="outline">
            {ref}
          </Badge>
        ))
      )}
    </Row>
  );
}

function VersionHistory({ projectId, epicId, decision }: { projectId: string; epicId: string; decision: TechDecision }) {
  const versions = useQuery({
    queryKey: queryKeys.decisionVersions(projectId, epicId, decision.key),
    queryFn: () => api.getDecisionVersions(projectId, epicId, decision.key),
  });
  if (versions.error) return <ErrorText role="alert">{errorMessage(versions.error)}</ErrorText>;
  if (!versions.data) return <Muted>Carregando…</Muted>;
  return (
    <PlainList as="ol" aria-label={`Versões de ${decision.key}`} $gap={2}>
      {[...versions.data].reverse().map((v) => (
        <li key={v.version} value={v.version}>
          <strong>
            v{v.version} · {v.title}
          </strong>{' '}
          <RepositoryChips repositories={v.repositories} />{' '}
          <Muted>{new Date(v.created_at).toLocaleString('pt-BR')}</Muted>
          <Markdown>{v.description}</Markdown>
        </li>
      ))}
    </PlainList>
  );
}

interface Props {
  projectId: string;
  epicId: string;
  decision: TechDecision;
  /** The last closed round: what it changed gets a badge and a diff. */
  lastRound?: TechRound | null;
  /** Aprovado / Revisar choice; the row is read-only without `onChange`. */
  choice?: DecisionDraft;
  onChange?: (change: Partial<DecisionDraft>) => void;
  /** The epic holds an approval: a decision covered by it gets the "aprovada" badge (AD-507). */
  approved?: boolean;
  /** Opens the card form for this decision (AD-511); the shortcut is hidden without it. */
  onCreateCard?: (decision: TechDecision) => void;
}

/**
 * One technical decision (feature 029): key, title, the requirements it serves, and its details, ADR and
 * history behind disclosures. `#D<n>` anchors to it (links from the Kanban cards). With `onChange`, it also
 * takes the user's Aprovado / Revisar choice and the comment of a review (FR-013, FR-014).
 */
export function DecisionRow({ projectId, epicId, decision, lastRound, choice, onChange, approved = false, onCreateCard }: Props) {
  const { current, previous } = decision;
  const [historyOpen, setHistoryOpen] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const changedOutside = lastRound != null && decision.changed_in_round_seq === lastRound.seq;
  const changedInLast = lastRound != null && previous != null && current.round_id === lastRound.id;
  const reviewing = choice?.state === 'review';
  const outsideLabel = lastRound?.kind === 'complement' ? 'alterada fora do escopo' : 'alterada nesta rodada';
  return (
    <DecisionCard
      as="li"
      id={decision.key}
      aria-label={`Decisão ${decision.key}`}
      $gap={2}
      $padding={3}
    >
      <Row $align="baseline" $gap={2}>
        <Text $mono $size="sm" $tone="muted">
          {decision.key}
        </Text>
        <strong>{current.title}</strong>
        <RequirementChips version={current} />
        <RepositoryChips repositories={current.repositories} />
        {decision.pending && (
          <Badge $tone="info" $variant="outline">
            nova, aguardando confirmação
          </Badge>
        )}
        {approved && !decision.pending && !changedOutside && decision.review_state === 'approved' && (
          <Badge $tone="success" $variant="outline">
            aprovada
          </Badge>
        )}
        {changedOutside && <Badge $tone="warning" $variant="outline">{outsideLabel}</Badge>}
        {!changedOutside && changedInLast && <Badge $tone="primary" $variant="outline">revisada nesta rodada</Badge>}
        {decision.review_state === 'review' && <Badge $tone="warning" $variant="outline">em revisão</Badge>}
        {onCreateCard && (
          <Button type="button" $variant="ghost" onClick={() => onCreateCard(decision)}>
            Criar card
          </Button>
        )}
        {onChange && (
          <DecisionControl
            aria-label={`Escolha para ${decision.key}`}
            options={[
              { value: 'approved', label: 'Aprovado' },
              { value: 'review', label: 'Revisar' },
            ]}
            value={reviewing ? 'review' : 'approved'}
            onChange={(next) => onChange({ state: next === 'review' ? 'review' : 'approved' })}
          />
        )}
      </Row>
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
          <Row>
            <ResetButton type="button" $tone="primary" onClick={() => setShowDiff((v) => !v)} aria-expanded={showDiff}>
              {showDiff ? 'Ocultar diferenças' : 'Ver diferenças'}
            </ResetButton>
          </Row>
          {showDiff && <DecisionDiff previous={previous} current={current} />}
        </>
      )}
      <Disclosure summary="Trade-offs e impactos">
        <Markdown>{`**Trade-offs**\n\n${current.tradeoffs}\n\n**Impactos**\n\n${current.impacts}`}</Markdown>
      </Disclosure>
      {current.adr && (
        <Disclosure summary="Ver ADR">
          <Markdown>{current.adr}</Markdown>
        </Disclosure>
      )}
      {decision.versions_count > 1 && (
        <Disclosure
          summary={`Histórico (${decision.versions_count} versões)`}
          onToggle={(e) => setHistoryOpen(e.currentTarget.open)}
        >
          {/* Fetched only once opened: a closed disclosure still renders its children. */}
          {historyOpen && <VersionHistory projectId={projectId} epicId={epicId} decision={decision} />}
        </Disclosure>
      )}
    </DecisionCard>
  );
}
