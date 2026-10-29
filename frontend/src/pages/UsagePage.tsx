import { useQuery } from '@tanstack/react-query';
import { lazy, Suspense } from 'react';
import styled from 'styled-components';
import { UsageAgentTable } from '../components/usage/UsageAgentTable';
import { UsageCards } from '../components/usage/UsageCards';
import { UsageFilters } from '../components/usage/UsageFilters';
import { UsageModelTable } from '../components/usage/UsageModelTable';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useUsageFilters } from '../hooks/useUsageFilters';
import { queryKeys } from '../hooks/useWebSocket';
import { USAGE_LABEL } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../styles/ui';

// Recharts is only needed here: kept out of the initial bundle.
const UsageChart = lazy(() => import('../components/usage/UsageChart'));

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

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

export function UsagePage() {
  useDocumentTitle(USAGE_LABEL);
  const { filters, query, update, setProject } = useUsageFilters();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const agents = useQuery({ queryKey: queryKeys.usageAgents, queryFn: () => api.getUsageAgents() });
  const summary = useQuery({ queryKey: queryKeys.usageSummary(query), queryFn: () => api.getUsageSummary(query) });
  const data = summary.data;
  const empty = data !== undefined && data.totals.runs === 0 && data.totals.no_data_runs === 0;

  return (
    <>
      <Header>
        <h1>{USAGE_LABEL}</h1>
        <Muted>Tokens e custo estimado das execuções do Claude disparadas pela plataforma.</Muted>
      </Header>
      <UsageFilters
        filters={filters}
        projects={projects.data ?? []}
        agents={agents.data ?? []}
        onChange={update}
        onProjectChange={(project) => setProject(project, agents.data ?? [])}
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
        </>
      )}
    </>
  );
}
