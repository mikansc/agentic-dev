import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ChevronDown, ChevronRight, Link2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { usageCallPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { columnLabel, type AgentRun, type AgentRunStatus, type ChainStepStatus, type RunUsage } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { CanWriteBadge, HarnessBadge } from '../agents/AgentCatalog';
import {
  Badge,
  Button,
  CodeBlock,
  ErrorText,
  InsetCard,
  Muted,
  Notice,
  PlainList,
  Row,
  Stack,
  StatusDotBadge,
  Text,
  type StatusTone,
} from '../ui';

export const RUN_STATUS_LABELS: Record<AgentRunStatus, string> = {
  pending: 'Na fila',
  running: 'Executando',
  success: 'Concluído',
  failed: 'Falhou',
  cancelled: 'Cancelado',
  skipped: 'Não executado',
};

function statusTone(status: ChainStepStatus): StatusTone {
  switch (status) {
    case 'running':
      return 'info';
    case 'success':
      return 'success';
    case 'failed':
      return 'danger';
    case 'cancelled':
      return 'warning';
    default:
      return 'neutral';
  }
}

/** Keeps the public `Status` export consumed by CardChain, now backed by the DS status dot. */
export function Status({ $status, ...rest }: { $status: ChainStepStatus } & React.HTMLAttributes<HTMLSpanElement>) {
  return <StatusDotBadge $tone={statusTone($status)} $pulse={$status === 'running'} {...rest} />;
}

export const WARNING_TEXT: Record<string, string> = {
  write_attempt: 'O agente tentou alterar o repositório sem permissão; as alterações foram desfeitas.',
  chain_input_truncated: 'A resposta do passo anterior era longa demais e foi truncada.',
  permission_denied: 'O agente teve ações negadas por falta de permissão.',
  handoff_truncated: 'O handoff recebido era longo demais e foi truncado no prompt.',
  handoff_retried: 'O bloco de handoff precisou ser corrigido em uma retomada somente leitura no runner.',
  handoff_unparsed: 'O bloco de handoff não pôde ser lido diretamente no runner e foi encaminhado à plataforma.',
  handoff_normalized: 'O handoff foi normalizado automaticamente pela plataforma.',
  envelope_normalized: 'A saída estruturada foi normalizada automaticamente pela plataforma.',
  effort_ignored: 'O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI.',
};

const USAGE_TAGS: Partial<Record<RunUsage['state'], string>> = { partial: 'consumo parcial', none: 'sem dados de uso' };

const runTokens = (u: RunUsage) => u.input_tokens + u.output_tokens + u.cache_read_tokens + u.cache_write_tokens;

/** `Quadro: PREFIXO · Nome` of the job, when the run carries its board (D8); a removed board shows nothing (D14). */
function boardLabel(run: AgentRun): string | null {
  return run.board_prefix && run.board_name ? `Quadro: ${run.board_prefix} · ${run.board_name}` : null;
}

/** Whether the job resumed from a later step or ran a single isolated step (Play, D15). */
function jobOriginLabel(list: AgentRun[]): string {
  const isolated = list.find((run) => run.isolated);
  if (isolated) return ` · execução isolada do passo ${isolated.step_index + 1}`;
  const first = list[0]!;
  return first.step_index > 0 ? ` · retomada a partir do passo ${first.step_index + 1}` : '';
}

/** `US$ 0,42 · 9,8 mil tokens`, with the breakdown and models in the tooltip (feature 020). */
function RunUsageLine({ usage }: { usage: RunUsage }) {
  const tag = USAGE_TAGS[usage.state];
  const detail = [
    `input ${usage.input_tokens} · output ${usage.output_tokens} · cache read ${usage.cache_read_tokens} · cache write ${usage.cache_write_tokens}`,
    ...usage.models.map((m) => `${m.model}: ${formatUsd(m.cost_usd)}`),
    'Custo estimado (preço de API)',
  ].join('\n');
  return (
    <Row $gap={2}>
      <Text
        data-testid="run-usage"
        $size="sm"
        $tone="muted"
        $numeric
        title={usage.state === 'none' ? undefined : detail}
      >
        {usage.cost_usd !== null && `${formatUsd(usage.cost_usd)} · `}
        {usage.state !== 'none' && `${formatTokens(runTokens(usage))} tokens`}
      </Text>
      {tag && <Badge $tone="warning">{tag}</Badge>}
    </Row>
  );
}

/** Sum of every run of the card, earlier jobs and restarts included. */
function CardUsageTotal({ runs }: { runs: AgentRun[] }) {
  const usages = runs.map((r) => r.usage).filter((u): u is RunUsage => !!u && u.state !== 'none');
  if (!usages.length) return null;
  const costs = usages.filter((u) => u.cost_usd !== null);
  const cost = costs.reduce((sum, u) => sum + (u.cost_usd ?? 0), 0);
  const tokens = usages.reduce((sum, u) => sum + runTokens(u), 0);
  return (
    <Text data-testid="card-usage-total" $size="sm" $tone="muted" $numeric title="Custo estimado (preço de API)">
      Total do card: {costs.length > 0 && `${formatUsd(cost)} · `}
      {formatTokens(tokens)} tokens
      {usages.some((u) => u.state === 'partial') && ' (inclui consumo parcial)'}
    </Text>
  );
}

function Collapsible({ label, children, initiallyOpen = false }: { label: string; children: React.ReactNode; initiallyOpen?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <div>
      <Button $variant="ghost" $size="sm" type="button" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />} {label}
      </Button>
      {open && children}
    </div>
  );
}

function RunStep({ run, showUsage, projectId }: { run: AgentRun; showUsage: boolean; projectId?: string }) {
  const { agent_snapshot: agent } = run;
  return (
    <InsetCard as="li" $gap={2} $radius="sm" $padding={2} data-testid={`run-step-${run.step_index}`}>
      <Row $gap={2}>
        <strong>
          {run.step_index + 1}. {agent.name}
        </strong>
        <Muted>v{agent.version}</Muted>
        {agent.effort != null && <HarnessBadge title="Esforço registrado no snapshot">{agent.effort}</HarnessBadge>}
        {agent.can_write && <CanWriteBadge />}
        <Status $status={run.status} data-status={run.status}>
          {RUN_STATUS_LABELS[run.status]}
        </Status>
      </Row>
      {run.warnings.map((w, i) => (
        <Notice key={i} $tone="warning" role="status" icon={<AlertTriangle size={13} />}>
          {WARNING_TEXT[w.code] ?? w.code} {w.detail && <Muted>({w.detail})</Muted>}
        </Notice>
      ))}
      {run.consumed_handoff && (
        <Muted data-testid="consumed-handoff">
          <Link2 size={11} /> Recebeu handoff de {columnLabel(run.consumed_handoff.column_key)} (v{run.consumed_handoff.version})
        </Muted>
      )}
      {showUsage && run.usage && <RunUsageLine usage={run.usage} />}
      {showUsage && projectId && run.usage_record_id && (
        <Link to={usageCallPath(projectId, run.usage_record_id)}>Ver chamada em Consumo</Link>
      )}
      {run.error && <ErrorText>{run.error}</ErrorText>}
      {run.skills_called.length > 0 && <Muted>Skills chamadas: {run.skills_called.join(', ')}</Muted>}
      {run.chained_input !== null && (
        <Collapsible label="Entrada recebida do passo anterior">
          <CodeBlock $maxHeight={360} $wrap>
            <Link2 size={11} /> {run.chained_input || '(vazia)'}
          </CodeBlock>
        </Collapsible>
      )}
      {run.status === 'success' || run.output ? (
        <Collapsible label="Resposta" initiallyOpen>
          <CodeBlock data-testid="run-output" $maxHeight={360} $wrap>
            {run.output || '(resposta vazia)'}
          </CodeBlock>
        </Collapsible>
      ) : null}
    </InsetCard>
  );
}

/** Agent step runs grouped by job (most recent job first), each with its answer, skills and warnings.
 * `showUsage` adds each run's Claude usage and the total (cards only); with `projectId`, each run links to its call. */
export function AgentRunList({
  runs,
  loading,
  error,
  showUsage = false,
  projectId,
}: {
  runs: AgentRun[] | undefined;
  loading?: boolean;
  error?: unknown;
  showUsage?: boolean;
  projectId?: string;
}) {
  if (error) return <ErrorText>{errorMessage(error)}</ErrorText>;
  if (loading) return <Muted>Carregando execuções…</Muted>;
  if (!runs?.length) return <Muted>Nenhuma execução de agente ainda.</Muted>;

  const jobs = new Map<string, AgentRun[]>();
  for (const run of runs) jobs.set(run.job_id, [...(jobs.get(run.job_id) ?? []), run]);
  const startedAt = (list: AgentRun[]) => list.map((r) => r.started_at).filter(Boolean).sort()[0];
  // The server lists the latest job first; keep that order and sort steps within each job.
  const ordered = [...jobs.values()].map((list) => [...list].sort((a, b) => a.step_index - b.step_index));

  return (
    <Stack $gap={3} data-testid="agent-runs">
      {showUsage && <CardUsageTotal runs={runs} />}
      {ordered.map((list, i) => {
        const board = boardLabel(list[0]!);
        return (
          <section key={list[0]!.job_id} aria-label={i === 0 ? 'Execução mais recente' : 'Execução anterior'}>
            <Muted>
              {i === 0 ? 'Execução mais recente' : 'Execução anterior'}
              {jobOriginLabel(list)}
              {board ? ` · ${board}` : ''}
              {startedAt(list) ? ` · ${new Date(startedAt(list)!).toLocaleString()}` : ''}
            </Muted>
            <PlainList as="ol" $gap={2}>
              {list.map((run) => (
                <RunStep key={run.id} run={run} showUsage={showUsage} projectId={projectId} />
              ))}
            </PlainList>
          </section>
        );
      })}
    </Stack>
  );
}

export function CardRuns({ cardId, projectId }: { cardId: string; projectId?: string }) {
  const runs = useQuery({ queryKey: queryKeys.cardRuns(cardId), queryFn: () => api.getCardRuns(cardId) });
  return <AgentRunList runs={runs.data} loading={runs.isLoading} error={runs.error} showUsage projectId={projectId} />;
}
