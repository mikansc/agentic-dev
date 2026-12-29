import { useQuery } from '@tanstack/react-query';
import { lazy, Suspense } from 'react';
import { useUsageEpics } from '../../hooks/useUsageEpics';
import { useUsageFilters } from '../../hooks/useUsageFilters';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row, Text } from '../../components/ui';
import { UsageAgentTable } from './UsageAgentTable';
import { HandoffMetricsPanel } from './HandoffMetricsPanel';
import { UsageCards } from './UsageCards';
import { UsageFilters } from './UsageFilters';
import { UsageCandidates } from './UsageCandidates';
import { UsageCallList } from './UsageCallList';
import { UsageModelTable } from './UsageModelTable';
import { UsageRepositoryTable } from './UsageRepositoryTable';
import { ORIGIN_TOTALS_NOTE, originSinceNote } from './labels';

// Recharts is only needed here: kept out of the initial bundle.
const UsageChart = lazy(() => import('./UsageChart'));

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR');
}

/** Agent usage of one project (feature 020), in the usage tab of the project properties. */
export function ProjectUsagePanel({ projectId }: { projectId: string }) {
  const { filters, query, callQuery, update } = useUsageFilters(projectId);
  const epics = useUsageEpics(projectId);
  const projectRepositories = useQuery({
    queryKey: queryKeys.projectAllRepositories(projectId),
    queryFn: () => api.listProjectRepositories(projectId, { includeUnlinked: true }),
  });
  const agents = useQuery({ queryKey: queryKeys.usageAgents(projectId), queryFn: () => api.getUsageAgents(projectId) });
  const summary = useQuery({ queryKey: queryKeys.usageSummary(query), queryFn: () => api.getUsageSummary(query) });
  const data = summary.data;
  const originRows = data?.agents.flatMap((agent) => (agent.origin_split ? [agent.origin_split] : [])) ?? [];
  const originNote = originSinceNote(
    data?.origin_since,
    originRows.reduce((sum, split) => sum + split.unidentified_calls, 0),
  );
  const empty = data !== undefined && data.totals.runs === 0 && data.totals.no_data_runs === 0;

  return (
    <>
      <Muted>Tokens e custo estimado das execuções de agentes disparadas pela plataforma neste projeto.</Muted>
      <UsageFilters
        filters={filters}
        agents={agents.data ?? []}
        epics={epics}
        repositories={projectRepositories.data}
        onChange={update}
      />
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
          <Muted as="p">
            Dados disponíveis desde {formatDay(data.data_since)}.
          </Muted>
          {data.totals.no_data_runs > 0 && (
            <Text as="p" $size="sm" $tone="warning" role="status">
              {data.totals.no_data_runs === 1
                ? '1 execução sem dados de uso'
                : `${data.totals.no_data_runs} execuções sem dados de uso`}{' '}
              (agentes com comando customizado ou runner desatualizado).
            </Text>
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
              {originNote && <Muted as="p">{originNote}</Muted>}
              {originRows.length > 0 && <Muted as="p">{ORIGIN_TOTALS_NOTE}</Muted>}
              <UsageAgentTable agents={data.agents} projectId={projectId} />
              {data.by_repository && data.by_repository.length > 0 && (
                <UsageRepositoryTable rows={data.by_repository} />
              )}
              {data.models.length > 0 && <UsageModelTable models={data.models} />}
            </>
          )}
          <UsageCandidates projectId={projectId} filters={filters} />
          <HandoffMetricsPanel projectId={projectId} query={{ from: query.from, to: query.to, tz: query.tz, project_id: projectId }} />
          <UsageCallList projectId={projectId} filters={filters} query={callQuery} onChange={update} />
        </>
      )}
    </>
  );
}
