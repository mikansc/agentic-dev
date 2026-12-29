import { useQuery } from '@tanstack/react-query';
import { Fragment } from 'react';
import { AgentEditLink } from '../agents/AgentEditLink';
import { Badge, Button, ErrorText, Muted, Panel, Row, Stack, Table, TableContainer, Td, Text, Th } from '../../components/ui';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { HandoffChars, HandoffMetricsQuery, HandoffStepMetrics } from '../../types/api';

function formatCharsSummary(chars: HandoffChars): string {
  if (chars.samples === 0 || chars.median === null || chars.p90 === null) return '—';
  return `${Math.round(chars.median).toLocaleString('pt-BR')} / ${Math.round(chars.p90).toLocaleString('pt-BR')} (${chars.samples})`;
}

/** Agents of a step: name as edit link (text when it has no valid id), version and runs as text, comma-separated. */
function StepAgents({ step, projectId }: { step: HandoffStepMetrics; projectId: string }) {
  if (step.agents.length === 0) return <>—</>;
  return (
    <>
      {step.agents.map((a, i) => (
        <Fragment key={`${a.agent_id ?? a.agent_name ?? 'unknown'}:${a.agent_version ?? 'none'}`}>
          {i > 0 && ', '}
          {a.agent_name === null ? (
            'Desconhecido'
          ) : (
            <AgentEditLink variant="inline" projectId={projectId} agentId={a.agent_id} name={a.agent_name} />
          )}
          {a.agent_version !== null && ` v${a.agent_version}`} ({a.runs})
        </Fragment>
      ))}
    </>
  );
}

function formatVersions(step: HandoffStepMetrics): string {
  const total = step.consumed_versions.reduce((sum, v) => sum + v.count, 0);
  if (total === 0) return '0';
  return `${step.consumed_versions.length} (${total}×)`;
}

/** Per-column and per-step handoff & context metrics panel (epic 04edd5a0, D15). */
export function HandoffMetricsPanel({ query, projectId }: { query: HandoffMetricsQuery; projectId: string }) {
  const metrics = useQuery({
    queryKey: queryKeys.handoffMetrics(query),
    queryFn: () => api.getHandoffMetrics(query),
  });
  const data = metrics.data;
  const steps = data?.steps ?? [];
  const totals = steps.reduce(
    (acc, step) => ({
      missing: acc.missing + step.missing_input_warnings,
      truncated: acc.truncated + step.extras_truncated,
      invalid: acc.invalid + step.handoff_invalid,
      recoveries: acc.recoveries + step.handoff_recoveries,
    }),
    { missing: 0, truncated: 0, invalid: 0, recoveries: 0 },
  );

  return (
    <Panel as="section" aria-label="Métricas por coluna e passo" $gap={3}>
      <Stack $gap={1}>
        <Text as="h3" $size="base" $weight={600}>
          Métricas por coluna e passo
        </Text>
        <Muted>
          Comparação pré-virada (handoff consumido) e pós-virada (contexto entregue), agrupada por coluna e passo mesmo
          com cópias de agentes.
        </Muted>
      </Stack>

      {metrics.isPending && <Muted>Carregando métricas…</Muted>}
      {metrics.error && (
        <Row $gap={2}>
          <ErrorText role="alert">{errorMessage(metrics.error)}</ErrorText>
          <Button type="button" $size="sm" onClick={() => void metrics.refetch()}>
            Tentar de novo
          </Button>
        </Row>
      )}

      {data && (
        <>
          <Row $gap={2} $wrap>
            <Badge $tone={totals.missing > 0 ? 'warning' : 'neutral'}>
              Avisos de entrada ausente: {totals.missing}
            </Badge>
            <Badge $tone={totals.truncated > 0 ? 'warning' : 'neutral'}>
              Cortes de extras: {totals.truncated}
            </Badge>
            <Badge $tone={totals.invalid > 0 ? 'danger' : 'neutral'}>
              HANDOFF_INVALID: {totals.invalid}
            </Badge>
            <Badge $tone={totals.recoveries > 0 ? 'info' : 'neutral'}>
              Recuperações: {totals.recoveries}
            </Badge>
          </Row>

          {steps.length === 0 ? (
            <Muted>Nenhuma execução de coluna neste período.</Muted>
          ) : (
            <TableContainer>
              <Table>
                <thead>
                  <tr>
                    <Th>Coluna / passo</Th>
                    <Th>Execuções</Th>
                    <Th>Falhas</Th>
                    <Th>Retrabalho</Th>
                    <Th>Pré-virada (med / p90)</Th>
                    <Th>Pós-virada (med / p90)</Th>
                    <Th>Agentes</Th>
                    <Th>Versões consumidas</Th>
                  </tr>
                </thead>
                <tbody>
                  {steps.map((step) => (
                    <tr key={`${step.board_id ?? 'none'}:${step.column_key}:${step.step_index}`}>
                      <Td>
                        <Text $weight={500}>
                          {step.column_name} · passo {step.step_index + 1}
                        </Text>
                      </Td>
                      <Td $align="right" $numeric>{step.executions}</Td>
                      <Td $align="right" $numeric>{step.failures}</Td>
                      <Td $align="right" $numeric>{step.rework}</Td>
                      <Td $align="right" $numeric>{formatCharsSummary(step.pre_rollout_chars)}</Td>
                      <Td $align="right" $numeric>{formatCharsSummary(step.post_rollout_chars)}</Td>
                      <Td><StepAgents step={step} projectId={projectId} /></Td>
                      <Td $align="right" $numeric>{formatVersions(step)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </TableContainer>
          )}
        </>
      )}
    </Panel>
  );
}
