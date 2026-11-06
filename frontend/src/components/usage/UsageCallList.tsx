import { useQuery } from '@tanstack/react-query';
import { useMemo, type ReactNode } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { CALLS_PAGE_SIZE, type UsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { usageCallPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Label, Muted, Panel, Row } from '../../styles/ui';
import type { AgentCall, AgentCallSort, AgentCallStageOption, UsageState } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { UsageTable } from './UsageAgentTable';
import { EstimateHint } from './UsageCards';
import { callStatusLabel, STATE_LABELS } from './labels';

const Bar = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: ${({ theme }) => theme.space(3)};
`;

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

const States = styled.fieldset`
  display: flex;
  gap: ${({ theme }) => theme.space(3)};
  border: none;
  margin: 0;
  padding: 0 0 8px;
  font-size: 13px;
  legend { font-size: 12px; color: ${({ theme }) => theme.colors.textMuted}; padding: 0; margin-bottom: 4px; }
  label { display: inline-flex; align-items: center; gap: 4px; }
`;

const Scroll = styled.div`
  overflow-x: auto;
`;

const Breakdown = styled.div`
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Tag = styled.span`
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.warning};
`;

const SortButton = styled.button`
  all: unset;
  cursor: pointer;
  color: inherit;
  &:focus-visible { outline: 2px solid ${({ theme }) => theme.colors.info}; }
`;

const Signature = styled.code`
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
`;

export const stageValue = (stage: Pick<AgentCallStageOption, 'stage_kind' | 'stage_key'>) =>
  `${stage.stage_kind}:${stage.stage_key}`;

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR');
}

export function callStateTag(state: UsageState) {
  return state === 'complete' ? null : <Tag>{`consumo ${STATE_LABELS[state]}`}</Tag>;
}

export function CallRow({ call, projectId }: { call: AgentCall; projectId: string }) {
  const { tokens } = call;
  return (
    <tr data-testid="call-row">
      <td>
        <Link to={usageCallPath(projectId, call.id)}>{new Date(call.occurred_at).toLocaleString('pt-BR')}</Link>
      </td>
      <td>{call.stage_label ?? '—'}</td>
      <td>
        {call.agent_name}
        {call.agent_version !== null && <Muted> v{call.agent_version}</Muted>}
      </td>
      <td>{callStatusLabel(call.run_status)}</td>
      <td>{STATE_LABELS[call.state]}</td>
      <td>
        {formatTokens(tokens.total)}
        <Breakdown>
          in {formatTokens(tokens.input)} · out {formatTokens(tokens.output)} · cache r {formatTokens(tokens.cache_read)} ·
          cache w {formatTokens(tokens.cache_write)}
        </Breakdown>
      </td>
      <td>{formatUsd(call.cost_usd)}</td>
      <td>{formatDuration(call.duration_ms)}</td>
      <td>{call.steps_reported ? (call.steps_count ?? 0) : <Muted>sem detalhe por passo</Muted>}</td>
      <td>{call.tool_signature ? <Signature>{call.tool_signature}</Signature> : '—'}</td>
    </tr>
  );
}

interface Props {
  projectId: string;
  filters: UsageFilters;
  query: Parameters<typeof api.getAgentCalls>[1];
  onChange: (patch: Partial<UsageFilters>) => void;
}

/** Calls of the project in the period, with stage and consumption-state filters, sorting and paging (RF-08 to RF-13). */
export function UsageCallList({ projectId, filters, query, onChange }: Props) {
  const calls = useQuery({ queryKey: queryKeys.agentCalls(projectId, query), queryFn: () => api.getAgentCalls(projectId, query) });
  const stageQuery = { from: query.from, to: query.to, tz: query.tz };
  const groups = useQuery({
    queryKey: queryKeys.agentCallGroups(projectId, stageQuery),
    queryFn: () => api.getAgentCallGroups(projectId, stageQuery),
  });
  const stages = useMemo(() => {
    const seen = new Map<string, string>();
    for (const g of groups.data?.items ?? []) {
      if (g.stage_kind && g.stage_key) seen.set(stageValue(g), g.stage_label ?? g.stage_key);
    }
    return [...seen];
  }, [groups.data]);

  const data = calls.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / CALLS_PAGE_SIZE)) : 1;
  const toggleState = (state: UsageState) =>
    onChange({ state: filters.state.includes(state) ? filters.state.filter((s) => s !== state) : [...filters.state, state] });
  const sortBy = (sort: AgentCallSort) =>
    onChange(filters.sort === sort ? { order: filters.order === 'desc' ? 'asc' : 'desc' } : { sort, order: 'desc' });
  const ariaSort = (sort: AgentCallSort) =>
    filters.sort === sort ? (filters.order === 'desc' ? 'descending' : 'ascending') : undefined;

  const header = (sort: AgentCallSort, label: string, hint?: ReactNode) => (
    <th aria-sort={ariaSort(sort)}>
      <SortButton type="button" onClick={() => sortBy(sort)}>
        {label}
      </SortButton>
      {hint && <> {hint}</>}
    </th>
  );

  return (
    <Panel aria-label="Chamadas">
      <h3 style={{ margin: 0 }}>Chamadas</h3>
      <Bar role="search" aria-label="Filtros das chamadas">
        <Label>
          Etapa
          <Select value={filters.stage ?? ''} onChange={(e) => onChange({ stage: e.target.value || null })}>
            <option value="">Todas as etapas</option>
            {stages.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Label>
        <States>
          <legend>Estado do consumo</legend>
          {(Object.keys(STATE_LABELS) as UsageState[]).map((s) => (
            <label key={s}>
              <input type="checkbox" checked={filters.state.includes(s)} onChange={() => toggleState(s)} />
              {STATE_LABELS[s][0]!.toUpperCase() + STATE_LABELS[s].slice(1)}
            </label>
          ))}
        </States>
      </Bar>
      {data && (
        <Muted>
          {data.steps_since
            ? `Detalhe por passo disponível desde ${formatDay(data.steps_since)}.`
            : 'Ainda não há chamadas com detalhe por passo.'}
        </Muted>
      )}
      {calls.isPending && <Muted>Carregando chamadas…</Muted>}
      {calls.error && (
        <Row $gap={2}>
          <ErrorText role="alert">{errorMessage(calls.error)}</ErrorText>
          <Button type="button" onClick={() => void calls.refetch()}>
            Tentar de novo
          </Button>
        </Row>
      )}
      {data && data.items.length === 0 && <Muted>Nenhuma chamada com esses filtros.</Muted>}
      {data && data.items.length > 0 && (
        <>
          <Scroll>
            <UsageTable>
              <thead>
                <tr>
                  {header('date', 'Data e hora')}
                  <th>Etapa</th>
                  <th>Agente</th>
                  <th>Status</th>
                  <th>Consumo</th>
                  {header('tokens', 'Tokens')}
                  {header('cost', 'Custo', <EstimateHint />)}
                  <th>Duração</th>
                  {header('steps', 'Passos')}
                  <th>Ferramentas</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((call) => (
                  <CallRow key={call.id} call={call} projectId={projectId} />
                ))}
              </tbody>
            </UsageTable>
          </Scroll>
          <Row $gap={2}>
            <Button type="button" disabled={filters.page === 0} onClick={() => onChange({ page: filters.page - 1 })}>
              Anterior
            </Button>
            <Muted>
              Página {filters.page + 1} de {pages} · {data.total} chamadas
            </Muted>
            <Button type="button" disabled={filters.page + 1 >= pages} onClick={() => onChange({ page: filters.page + 1 })}>
              Próxima
            </Button>
          </Row>
        </>
      )}
    </Panel>
  );
}
