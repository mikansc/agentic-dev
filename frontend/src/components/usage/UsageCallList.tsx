import { useQuery } from '@tanstack/react-query';
import { useMemo, type ReactNode } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import {
  Badge,
  Button,
  CheckboxField,
  ErrorText,
  Fieldset,
  InlineCode,
  Label,
  Muted,
  PaginationBar,
  Panel,
  Row,
  Select,
  SortableTh,
  Table,
  TableContainer,
  Td,
  Th,
} from '../../components/ui';
import { CALLS_PAGE_SIZE, type UsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { usageCallPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import type { AgentCall, AgentCallSort, AgentCallStageOption, UsageState } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { EstimateHint } from './UsageCards';
import { callStatusLabel, STATE_LABELS } from './labels';

const Bar = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: ${({ theme }) => theme.space(3)};
`;

const Breakdown = styled.div`
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

export const stageValue = (stage: Pick<AgentCallStageOption, 'stage_kind' | 'stage_key'>) =>
  `${stage.stage_kind}:${stage.stage_key}`;

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR');
}

export function callStateTag(state: UsageState) {
  return state === 'complete' ? null : <Badge $tone="warning">{`consumo ${STATE_LABELS[state]}`}</Badge>;
}

export function CallRow({ call, projectId }: { call: AgentCall; projectId: string }) {
  const { tokens } = call;
  return (
    <tr data-testid="call-row">
      <Td>
        <Link to={usageCallPath(projectId, call.id)}>{new Date(call.occurred_at).toLocaleString('pt-BR')}</Link>
      </Td>
      <Td>{call.stage_label ?? '—'}</Td>
      <Td>
        {call.agent_name}
        {call.agent_version !== null && <Muted> v{call.agent_version}</Muted>}
      </Td>
      <Td>{callStatusLabel(call.run_status)}</Td>
      <Td>{STATE_LABELS[call.state]}</Td>
      <Td $align="right" $numeric>
        {formatTokens(tokens.total)}
        <Breakdown>
          in {formatTokens(tokens.input)} · out {formatTokens(tokens.output)} · cache r {formatTokens(tokens.cache_read)} ·
          cache w {formatTokens(tokens.cache_write)}
        </Breakdown>
      </Td>
      <Td $align="right" $numeric>
        {formatUsd(call.cost_usd)}
      </Td>
      <Td $align="right" $numeric>
        {formatDuration(call.duration_ms)}
      </Td>
      <Td $align="right" $numeric>
        {call.steps_reported ? (call.steps_count ?? 0) : <Muted>sem detalhe por passo</Muted>}
      </Td>
      <Td>{call.tool_signature ? <InlineCode>{call.tool_signature}</InlineCode> : '—'}</Td>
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
    filters.sort === sort ? (filters.order === 'desc' ? 'descending' : 'ascending') : 'none';

  const header = (sort: AgentCallSort, label: string, hint?: ReactNode) => (
    <SortableTh sort={ariaSort(sort)} onSort={() => sortBy(sort)}>
      {label}
      {hint && <> {hint}</>}
    </SortableTh>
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
        <Fieldset>
          <legend>Estado do consumo</legend>
          <Row $gap={3}>
            {(Object.keys(STATE_LABELS) as UsageState[]).map((s) => (
              <CheckboxField
                key={s}
                label={STATE_LABELS[s][0]!.toUpperCase() + STATE_LABELS[s].slice(1)}
                checked={filters.state.includes(s)}
                onChange={() => toggleState(s)}
              />
            ))}
          </Row>
        </Fieldset>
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
          <TableContainer>
            <Table>
              <thead>
                <tr>
                  {header('date', 'Data e hora')}
                  <Th>Etapa</Th>
                  <Th>Agente</Th>
                  <Th>Status</Th>
                  <Th>Consumo</Th>
                  {header('tokens', 'Tokens')}
                  {header('cost', 'Custo', <EstimateHint />)}
                  <Th>Duração</Th>
                  {header('steps', 'Passos')}
                  <Th>Ferramentas</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((call) => (
                  <CallRow key={call.id} call={call} projectId={projectId} />
                ))}
              </tbody>
            </Table>
          </TableContainer>
          <PaginationBar
            page={filters.page}
            totalPages={pages}
            totalItems={data.total}
            itemLabel="chamadas"
            onPageChange={(page) => onChange({ page })}
          />
        </>
      )}
    </Panel>
  );
}
