import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { browserTimeZone, type UsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { AgentCallGroup } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { EstimateHint } from './UsageCards';
import { stageValue } from './UsageCallList';
import { UsageTriage } from './UsageTriage';

const Group = styled.article`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.bg};
`;

const Metrics = styled.dl`
  display: flex;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(4)};
  margin: 0;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  dt { font-size: 11px; color: ${({ theme }) => theme.colors.textMuted}; }
  dd { margin: 0; }
`;

const Signals = styled.ul`
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
`;

const Signature = styled.code`
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
`;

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
    <Group data-testid="candidate" aria-label={`${group.agent_name} · ${group.stage_label ?? 'Sem etapa'}`}>
      <Row $gap={2} $justify="space-between">
        <strong>
          {group.agent_name}
          {group.deleted && <Muted> (excluído)</Muted>}
          <Muted> · {group.stage_label ?? group.stage_key ?? 'Sem etapa'}</Muted>
        </strong>
        <Link to={{ search: `?${next}` }}>Ver chamadas</Link>
      </Row>
      <Metrics>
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
        {group.calls_without_cost > 0 && (
          <div>
            <dt>Sem custo</dt>
            <dd>
              {group.calls_without_cost === 1 ? '1 chamada sem custo' : `${group.calls_without_cost} chamadas sem custo`}
            </dd>
          </div>
        )}
      </Metrics>
      {group.top_signatures.length > 0 && (
        <Row $gap={2}>
          <Muted>Assinaturas mais comuns:</Muted>
          {group.top_signatures.map((s) => (
            <span key={s.tool_signature}>
              <Signature>{s.tool_signature}</Signature>
              <Muted> ×{s.calls}</Muted>
            </span>
          ))}
        </Row>
      )}
      {active.length === 0 ? (
        <Muted>Nenhum sinal de economia ativo.</Muted>
      ) : (
        <Signals aria-label="Sinais de economia">
          {active.map((s) => (
            <li key={s.key}>
              <strong>{s.label}</strong>
              <Muted> — alavanca: {s.lever}</Muted>
            </li>
          ))}
        </Signals>
      )}
      <UsageTriage key={group.triage ? `${group.triage.decided_at}:${group.triage.decision}` : 'none'} group={group} projectId={projectId} />
    </Group>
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

  return (
    <Panel aria-label="Candidatos à economia">
      <h3 style={{ margin: 0 }}>Candidatos à economia</h3>
      <Muted>Chamadas do mesmo agente na mesma etapa, com os sinais de onde dá para gastar menos.</Muted>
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
