import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import {
  Button,
  DescriptionList,
  ErrorText,
  InlineCode,
  Muted,
  Panel,
  Row,
  Table,
  TableContainer,
  Td,
  Text,
  Th,
} from '../../components/ui';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import type { AgentCallDetail, AgentCallStep, TokenTotals } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { callStateTag } from './UsageCallList';
import { callStatusLabel, ESTIMATE_LABEL, STATE_LABELS } from './labels';

const Steps = styled.ol`
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1.5)};
`;

const Step = styled.li`
  list-style: none;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1)};
  font-size: ${({ theme }) => theme.fontSize.md};
`;

const Tools = styled.ul`
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(1.5)};
  li { list-style: none; }
`;

const breakdown = (t: TokenTotals) =>
  `in ${formatTokens(t.input)} · out ${formatTokens(t.output)} · cache r ${formatTokens(t.cache_read)} · cache w ${formatTokens(t.cache_write)}`;

function StepItem({ step }: { step: AgentCallStep }) {
  return (
    <Step data-testid="call-step">
      <Row $gap={2}>
        <strong>Passo {step.position + 1}</strong>
        <Muted>{step.model ?? 'modelo desconhecido'}</Muted>
      </Row>
      <span>
        {formatTokens(step.tokens.total)} tokens <Muted>({breakdown(step.tokens)})</Muted>
      </span>
      <span>{step.text_chars === null ? 'text_chars: —' : `text_chars: ${step.text_chars}`}</span>
      {step.tools.length > 0 ? (
        <Tools aria-label="Ferramentas">
          {step.tools.map((tool, i) => (
            <li key={i}>
              <InlineCode>{tool.target ? `${tool.name} ${tool.target}` : tool.name}</InlineCode>
            </li>
          ))}
        </Tools>
      ) : (
        <Muted>sem ferramentas</Muted>
      )}
    </Step>
  );
}

const SummaryHeading = styled.h2`
  margin: 0;
`;

const StepsHeading = styled.h3`
  margin: 0;
`;

export function CallDetailView({ call, projectId }: { call: AgentCallDetail; projectId: string }) {
  const tag = callStateTag(call.state);
  return (
    <>
      <Panel aria-label="Resumo da chamada">
        <Row $gap={2}>
          <SummaryHeading>
            {call.agent_name}
            {call.agent_version !== null && ` v${call.agent_version}`}
          </SummaryHeading>
          {tag}
        </Row>
        <DescriptionList $layout="grid">
          <div>
            <dt>Data e hora</dt>
            <dd>{new Date(call.occurred_at).toLocaleString('pt-BR')}</dd>
          </div>
          <div>
            <dt>Etapa</dt>
            <dd>{call.stage_label ?? '—'}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>{callStatusLabel(call.run_status)}</dd>
          </div>
          <div>
            <dt>Estado do consumo</dt>
            <dd>{STATE_LABELS[call.state]}</dd>
          </div>
          <div>
            <dt>Custo ({ESTIMATE_LABEL})</dt>
            <dd data-testid="call-cost">{formatUsd(call.cost_usd)}</dd>
          </div>
          <div>
            <dt>Tokens</dt>
            <dd>
              {formatTokens(call.tokens.total)} <Muted>({breakdown(call.tokens)})</Muted>
            </dd>
          </div>
          <div>
            <dt>Duração</dt>
            <dd>{formatDuration(call.duration_ms)}</dd>
          </div>
          <div>
            <dt>Turnos</dt>
            <dd>{call.num_turns ?? '—'}</dd>
          </div>
          <div>
            <dt>Ferramentas</dt>
            <dd>{call.tool_signature ?? '—'}</dd>
          </div>
        </DescriptionList>
        {call.state === 'partial' && (
          <Text as="p" $tone="warning" role="status">
            Chamada interrompida antes do resultado final: os passos coletados estão abaixo e o custo não foi calculado.
          </Text>
        )}
        {call.state === 'none' && (
          <Text as="p" $tone="warning" role="status">
            Esta chamada não tem dados de consumo.
          </Text>
        )}
      </Panel>
      {call.models.length > 0 && (
        <Panel aria-label="Consumo por modelo">
          <TableContainer>
            <Table>
              <thead>
                <tr>
                  <Th>Modelo</Th>
                  <Th>Input</Th>
                  <Th>Output</Th>
                  <Th>Cache read</Th>
                  <Th>Cache write</Th>
                  <Th>Custo</Th>
                </tr>
              </thead>
              <tbody>
                {call.models.map((m) => (
                  <tr key={m.model}>
                    <Td><InlineCode>{m.model}</InlineCode></Td>
                    <Td $align="right" $numeric>{formatTokens(m.input_tokens)}</Td>
                    <Td $align="right" $numeric>{formatTokens(m.output_tokens)}</Td>
                    <Td $align="right" $numeric>{formatTokens(m.cache_read_tokens)}</Td>
                    <Td $align="right" $numeric>{formatTokens(m.cache_write_tokens)}</Td>
                    <Td $align="right" $numeric>{formatUsd(m.cost_usd)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableContainer>
        </Panel>
      )}
      <Panel aria-label="Passos">
        <StepsHeading>Passos</StepsHeading>
        {!call.steps_reported ? (
          <Muted>sem detalhe por passo</Muted>
        ) : call.steps.length === 0 ? (
          <Muted>Nenhum passo coletado.</Muted>
        ) : (
          <Steps>
            {[...call.steps]
              .sort((a, b) => a.position - b.position)
              .map((step) => (
                <StepItem key={step.position} step={step} />
              ))}
          </Steps>
        )}
      </Panel>
      <Link to={projectSettingsPath(projectId, 'usage')}>← Voltar para Consumo</Link>
    </>
  );
}

/** One agent call with its totals, models and steps in order (RF-12, RF-13). */
export function UsageCallDetail({ projectId, callId }: { projectId: string; callId: string }) {
  const call = useQuery({ queryKey: queryKeys.agentCall(projectId, callId), queryFn: () => api.getAgentCall(projectId, callId) });
  if (call.isPending) return <Muted>Carregando chamada…</Muted>;
  if (call.error)
    return (
      <Row $gap={2}>
        <ErrorText role="alert">{errorMessage(call.error)}</ErrorText>
        <Button type="button" onClick={() => void call.refetch()}>
          Tentar de novo
        </Button>
        <Link to={projectSettingsPath(projectId, 'usage')}>← Voltar para Consumo</Link>
      </Row>
    );
  return <CallDetailView call={call.data} projectId={projectId} />;
}
