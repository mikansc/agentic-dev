import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { browserTimeZone, type UsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import {
  Badge,
  Button,
  DescriptionList,
  ErrorText,
  InlineCode,
  InsetCard,
  Muted,
  Panel,
  PlainList,
  Row,
  SectionHeader,
  Text,
} from '../../components/ui';
import type { AgentCallGroup } from '../../types/api';
import { formatOriginTokens, formatTokens, formatUsd, tokenBreakdown } from '../../utils/formatUsage';
import { AgentEditLink } from '../agents/AgentEditLink';
import { EstimateHint } from './UsageCards';
import {
  MAIN_ORIGIN_COLUMN,
  originSinceNote,
  PARTIAL_ORIGIN_BADGE,
  PARTIAL_ORIGIN_HINT,
  SUBAGENT_ORIGIN_COLUMN,
  UNIDENTIFIED_ORIGIN_COLUMN,
} from './labels';
import { stageValue } from './UsageCallList';
import { UsageTriage } from './UsageTriage';

/** The agent key the call list filters by: its id, or project + name once the agent was deleted. */
export const groupAgentKey = (group: Pick<AgentCallGroup, 'agent_id' | 'agent_name'>, projectId: string) =>
  group.agent_id ?? `deleted:${projectId}:${group.agent_name}`;

function GroupCard({ group, projectId }: { group: AgentCallGroup; projectId: string }) {
  const [params] = useSearchParams();
  const next = new URLSearchParams(params);
  next.set('agent', groupAgentKey(group, projectId));
  if (group.stage_kind && group.stage_key) next.set('stage', stageValue(group));
  else next.delete('stage');
  next.delete('page');
  const active = group.signals.filter((s) => s.active);

  return (
    <InsetCard
      as="article"
      data-testid="candidate"
      aria-label={`${group.agent_name} · ${group.stage_label ?? 'Sem etapa'}`}
      $gap={2}
      $radius="sm"
    >
      <Row $gap={2} $justify="space-between">
        <Text $weight={600}>
          <AgentEditLink
            variant="inline"
            projectId={projectId}
            agentId={group.deleted ? null : group.agent_id}
            name={group.agent_name}
          />
          {group.deleted && <Muted> (excluído)</Muted>}
          <Muted> · {group.stage_label ?? group.stage_key ?? 'Sem etapa'}</Muted>
        </Text>
        <Link to={{ search: `?${next}` }}>Ver chamadas</Link>
      </Row>
      <DescriptionList $layout="inline">
        <div>
          <dt>Chamadas</dt>
          <dd>{group.calls}</dd>
        </div>
        <div>
          <dt>
            Custo conhecido <EstimateHint />
          </dt>
          <dd>{formatUsd(group.cost_usd)}</dd>
        </div>
        <div>
          <dt>Custo médio</dt>
          <dd>{formatUsd(group.avg_cost_usd)}</dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>{formatTokens(group.tokens.total)}</dd>
        </div>
        {group.origin_split && (
          <>
            <div>
              <dt>{MAIN_ORIGIN_COLUMN}</dt>
              <dd title={group.origin_split.main ? tokenBreakdown(group.origin_split.main) : undefined}>
                {formatOriginTokens(group.origin_split.main)}
                {group.origin_split.partial_calls > 0 && (
                  <>
                    {' '}
                    <Badge $tone="warning" title={PARTIAL_ORIGIN_HINT}>{PARTIAL_ORIGIN_BADGE}</Badge>
                  </>
                )}
              </dd>
            </div>
            <div>
              <dt>{SUBAGENT_ORIGIN_COLUMN}</dt>
              <dd title={group.origin_split.subagent ? tokenBreakdown(group.origin_split.subagent) : undefined}>
                {formatOriginTokens(group.origin_split.subagent)}
              </dd>
            </div>
            <div>
              <dt>{UNIDENTIFIED_ORIGIN_COLUMN}</dt>
              <dd title={tokenBreakdown(group.origin_split.unidentified)}>
                {formatOriginTokens(group.origin_split.unidentified)}
              </dd>
            </div>
          </>
        )}
        {group.calls_without_cost > 0 && (
          <div>
            <dt>Sem custo</dt>
            <dd>
              {group.calls_without_cost === 1 ? '1 chamada sem custo' : `${group.calls_without_cost} chamadas sem custo`}
            </dd>
          </div>
        )}
      </DescriptionList>
      {group.top_signatures.length > 0 && (
        <Row $gap={2}>
          <Muted>Assinaturas mais comuns:</Muted>
          {group.top_signatures.map((s) => (
            <span key={s.tool_signature}>
              <InlineCode>{s.tool_signature}</InlineCode>
              <Muted> ×{s.calls}</Muted>
            </span>
          ))}
        </Row>
      )}
      {active.length === 0 ? (
        <Muted>Nenhum sinal de economia ativo.</Muted>
      ) : (
        <PlainList $gap={1} aria-label="Sinais de economia">
          {active.map((s) => (
            <li key={s.key}>
              <Text $weight={600}>{s.label}</Text>
              <Muted> — alavanca: {s.lever}</Muted>
            </li>
          ))}
        </PlainList>
      )}
      <UsageTriage key={group.triage ? `${group.triage.decided_at}:${group.triage.decision}` : 'none'} group={group} projectId={projectId} />
    </InsetCard>
  );
}

interface Props {
  projectId: string;
  filters: UsageFilters;
}

/** Calls grouped by stage + agent with savings signals (RF-14 to RF-17), for the period of the usage filters. */
export function UsageCandidates({ projectId, filters }: Props) {
  const query = { from: filters.from, to: filters.to, tz: browserTimeZone() };
  const groups = useQuery({
    queryKey: queryKeys.agentCallGroups(projectId, query),
    queryFn: () => api.getAgentCallGroups(projectId, query),
  });
  const items = groups.data?.items ?? [];
  const originNote = originSinceNote(
    groups.data?.origin_since,
    items.reduce((sum, group) => sum + (group.origin_split?.unidentified_calls ?? 0), 0),
  );

  return (
    <Panel aria-label="Candidatos à economia">
      <SectionHeader level={3} title="Candidatos à economia" />
      <Muted>Chamadas do mesmo agente na mesma etapa, com os sinais de onde dá para gastar menos.</Muted>
      {originNote && <Muted as="p">{originNote}</Muted>}
      {groups.isPending && <Muted>Carregando candidatos…</Muted>}
      {groups.error && (
        <Row $gap={2}>
          <ErrorText role="alert">{errorMessage(groups.error)}</ErrorText>
          <Button type="button" onClick={() => void groups.refetch()}>
            Tentar de novo
          </Button>
        </Row>
      )}
      {groups.data && items.length === 0 && <Muted>Nenhuma chamada neste período.</Muted>}
      {items.map((group) => (
        <GroupCard key={`${group.stage_kind}:${group.stage_key}:${groupAgentKey(group, projectId)}`} group={group} projectId={projectId} />
      ))}
    </Panel>
  );
}
