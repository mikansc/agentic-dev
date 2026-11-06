import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { AgentCallDetail, AgentCallStep, TokenTotals } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { callStateTag } from './UsageCallList';
import { UsageTable } from './UsageAgentTable';
import { callStatusLabel, ESTIMATE_LABEL, STATE_LABELS } from './labels';

const Facts = styled.dl`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
  margin: 0;
  dt { font-size: 12px; color: ${({ theme }) => theme.colors.textMuted}; }
  dd { margin: 2px 0 0; font-variant-numeric: tabular-nums; }
`;

const Steps = styled.ol`
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

const Step = styled.li`
  list-style: none;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
`;

const Tools = styled.ul`
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  li { list-style: none; }
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

const Notice = styled.p`
  margin: 0;
  font-size: 13px;
  color: ${({ theme }) => theme.colors.warning};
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
              <code>{tool.target ? `${tool.name} ${tool.target}` : tool.name}</code>
            </li>
          ))}
        </Tools>
      ) : (
        <Muted>sem ferramentas</Muted>
      )}
    </Step>
  );
}

export function CallDetailView({ call, projectId }: { call: AgentCallDetail; projectId: string }) {
  const tag = callStateTag(call.state);
  return (
    <>
      <Panel aria-label="Resumo da chamada">
        <Row $gap={2}>
          <h2 style={{ margin: 0 }}>
            {call.agent_name}
            {call.agent_version !== null && ` v${call.agent_version}`}
          </h2>
          {tag}
        </Row>
        <Facts>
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
        </Facts>
        {call.state === 'partial' && (
          <Notice role="status">
            Chamada interrompida antes do resultado final: os passos coletados estão abaixo e o custo não foi calculado.
          </Notice>
        )}
        {call.state === 'none' && <Notice role="status">Esta chamada não tem dados de consumo.</Notice>}
      </Panel>
      {call.models.length > 0 && (
        <Panel aria-label="Consumo por modelo">
          <UsageTable>
            <thead>
              <tr>
                <th>Modelo</th>
                <th>Input</th>
                <th>Output</th>
                <th>Cache read</th>
                <th>Cache write</th>
                <th>Custo</th>
              </tr>
            </thead>
            <tbody>
              {call.models.map((m) => (
                <tr key={m.model}>
                  <td>{m.model}</td>
                  <td>{formatTokens(m.input_tokens)}</td>
                  <td>{formatTokens(m.output_tokens)}</td>
                  <td>{formatTokens(m.cache_read_tokens)}</td>
                  <td>{formatTokens(m.cache_write_tokens)}</td>
                  <td>{formatUsd(m.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </UsageTable>
        </Panel>
      )}
      <Panel aria-label="Passos">
        <h3 style={{ margin: 0 }}>Passos</h3>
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
