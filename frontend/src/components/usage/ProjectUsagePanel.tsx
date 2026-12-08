import { useQuery } from '@tanstack/react-query';
import { lazy, Suspense } from 'react';
import styled from 'styled-components';
import { useUsageEpics } from '../../hooks/useUsageEpics';
import { useUsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../components/ui';
import { UsageAgentTable } from './UsageAgentTable';
import { UsageCards } from './UsageCards';
import { UsageFilters } from './UsageFilters';
import { UsageCandidates } from './UsageCandidates';
import { UsageCallList } from './UsageCallList';
import { UsageModelTable } from './UsageModelTable';

// Recharts is only needed here: kept out of the initial bundle.
const UsageChart = lazy(() => import('./UsageChart'));

const Notice = styled.p`
  margin: 0;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Warning = styled(Notice)`
  color: ${({ theme }) => theme.colors.warning};
`;

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR');
}

/** Claude usage of one project (feature 020), in the usage tab of the project properties. */
export function ProjectUsagePanel({ projectId }: { projectId: string }) {
  const { filters, query, callQuery, update } = useUsageFilters(projectId);
  const epics = useUsageEpics(projectId);
  const agents = useQuery({ queryKey: queryKeys.usageAgents(projectId), queryFn: () => api.getUsageAgents(projectId) });
  const summary = useQuery({ queryKey: queryKeys.usageSummary(query), queryFn: () => api.getUsageSummary(query) });
  const data = summary.data;
  const empty = data !== undefined && data.totals.runs === 0 && data.totals.no_data_runs === 0;

  return (
    <>
      <Muted>Tokens e custo estimado das execuções do Claude disparadas pela plataforma neste projeto.</Muted>
      <UsageFilters filters={filters} agents={agents.data ?? []} epics={epics} onChange={update} />
      {summary.isPending && <Muted>Carregando…</Muted>}
      {summary.error && (
        <Row $gap={2}>
          <ErrorText role="alert">{errorMessage(summary.error)}</ErrorText>
          <Button type="button" onClick={() => void summary.refetch()}>
            Tentar de novo
          </Button>
        </Row>
      )}
      {data && data.data_since === null && (
        <Panel>
          <Muted>Os dados de consumo começam a ser coletados a partir das próximas execuções de agentes.</Muted>
        </Panel>
      )}
      {data && data.data_since !== null && (
        <>
          <Notice>Dados disponíveis desde {formatDay(data.data_since)}.</Notice>
          {data.totals.no_data_runs > 0 && (
            <Warning role="status">
              {data.totals.no_data_runs === 1
                ? '1 execução sem dados de uso'
                : `${data.totals.no_data_runs} execuções sem dados de uso`}{' '}
              (agentes com comando customizado ou runner desatualizado).
            </Warning>
          )}
          <UsageCards totals={data.totals} />
          {empty ? (
            <Panel>
              <Muted>Nenhuma execução neste período.</Muted>
            </Panel>
          ) : (
            <>
              <Suspense fallback={<Muted>Carregando gráfico…</Muted>}>
                <UsageChart summary={data} />
              </Suspense>
              <UsageAgentTable agents={data.agents} />
              {data.models.length > 0 && <UsageModelTable models={data.models} />}
            </>
          )}
          <UsageCandidates projectId={projectId} filters={filters} />
          <UsageCallList projectId={projectId} filters={filters} query={callQuery} onChange={update} />
        </>
      )}
    </>
  );
}
