import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import styled from 'styled-components';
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
  Table,
  TableContainer,
  Td,
  Text,
  Th,
} from '../../components/ui';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectSettingsPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import type { AgentCallDetail, AgentCallStep, OriginBucket, OriginSplit, TokenTotals } from '../../types/api';
import { formatDuration, formatTokens, formatUsd } from '../../utils/formatUsage';
import { AgentEditLink } from '../agents/AgentEditLink';
import { callStateTag } from './UsageCallList';
import {
  callStatusLabel,
  ESTIMATE_LABEL,
  NOT_REPORTED_LABEL,
  originLabel,
  PARTIAL_SPLIT_NOTE,
  STATE_LABELS,
  stepCount,
  stepsWithoutTokensLabel,
  UNIDENTIFIED_ORIGIN_LABEL,
  UNIDENTIFIED_SPLIT_NOTE,
} from './labels';

const Steps = styled(PlainList).attrs({ as: 'ol', $gap: 1.5 })``;

const Step = styled(InsetCard).attrs({ as: 'li', $radius: 'sm', $gap: 1 })`
  list-style: none;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  font-size: ${({ theme }) => theme.fontSize.md};
`;

const Tools = styled(PlainList).attrs({ $inline: true, $gap: 1.5 })`
  flex-wrap: wrap;

`;

const breakdown = (t: TokenTotals) =>
  `in ${formatTokens(t.input)} · out ${formatTokens(t.output)} · cache r ${formatTokens(t.cache_read)} · cache w ${formatTokens(t.cache_write)}`;

function StepItem({ step }: { step: AgentCallStep }) {
  return (
    <Step data-testid="call-step">
      <Row $gap={2}>
        <strong>Passo {step.position + 1}</strong>
        <Muted>{step.model ?? 'modelo desconhecido'}</Muted>
        <Badge $tone={step.origin === null ? 'warning' : 'neutral'}>{originLabel(step.origin)}</Badge>
      </Row>
      {step.tokens_reported ? (
        <span>
          {formatTokens(step.tokens.total)} tokens <Muted>({breakdown(step.tokens)})</Muted>
        </span>
      ) : (
        <Muted>{NOT_REPORTED_LABEL}</Muted>
      )}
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

/** Steps and tokens of one origin; a bucket with steps but no counters is "not reported", not "0 tokens" (D18). */
function OriginLine({ label, bucket }: { label: string; bucket: OriginBucket }) {
  const tokens =
    bucket.steps > 0 && bucket.tokens.total === 0 ? NOT_REPORTED_LABEL : `${formatTokens(bucket.tokens.total)} tokens`;
  return (
    <li data-testid="origin-line">
      {stepCount(bucket.steps)} {label} <Muted>· {tokens}</Muted>
    </li>
  );
}

function OriginSummary({ split, stepsWithoutTokens }: { split: OriginSplit; stepsWithoutTokens: number }) {
  return (
    <section aria-label="Passos por origem">
      <StepsHeading>Passos por origem</StepsHeading>
      <PlainList $gap={1}>
        {split.main && <OriginLine label="do agente principal" bucket={split.main} />}
        {split.subagent && (
          <OriginLine label={split.subagent.steps === 1 ? 'de subagente' : 'de subagentes'} bucket={split.subagent} />
        )}
        {split.unidentified && (
          <OriginLine label={`de ${UNIDENTIFIED_ORIGIN_LABEL}`} bucket={split.unidentified} />
        )}
      </PlainList>
      {split.unidentified && (
        <Text as="p" $tone="muted">
          {UNIDENTIFIED_SPLIT_NOTE}
        </Text>
      )}
      {split.partial && (
        <Text as="p" $tone="warning" role="status">
          {PARTIAL_SPLIT_NOTE}
        </Text>
      )}
      {stepsWithoutTokens > 0 && <Text as="p" $tone="muted">{stepsWithoutTokensLabel(stepsWithoutTokens)}</Text>}
    </section>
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
            <AgentEditLink variant="inline" projectId={projectId} agentId={call.agent_id} name={call.agent_name} />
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
            <dd data-testid="call-tokens">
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
        {call.origin_split && (
          <OriginSummary
            split={call.origin_split}
            stepsWithoutTokens={call.steps.filter((step) => !step.tokens_reported).length}
          />
        )}
        {call.state === 'partial' && (
          <Text as="p" $tone="warning" role="status">
            Consumo parcial: a chamada foi interrompida antes do resultado final ou não há preço cadastrado para calcular o custo.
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
