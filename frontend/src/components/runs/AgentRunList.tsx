import { useQuery } from '@tanstack/react-query';
import { AlertTriangle } from 'lucide-react';
import { Link } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { usageCallPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import {
  type AgentRun,
  type AgentRunStatus,
  type ChainStepStatus,
  type RunContextSummary,
  type RunWarningCode,
  type RunUsage,
} from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { CanWriteBadge, HarnessBadge } from '../agents/AgentCatalog';
import { AgentEditLink } from '../agents/AgentEditLink';
import {
  Collapsible,
  FALLBACK_WITHOUT_SECOND_ATTEMPT,
  FallbackNotice,
  PrimaryAttemptSection,
  RunUsageLine,
  runTokens,
} from './FallbackPresentation';
import {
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

export const WARNING_TEXT: Record<RunWarningCode, string> = {
  write_attempt: 'O agente tentou alterar o repositório sem permissão; as alterações foram desfeitas.',
  chain_input_truncated: 'A resposta do passo anterior era longa demais e foi truncada.',
  permission_denied: 'O agente teve ações negadas por falta de permissão.',
  handoff_truncated: 'O handoff recebido era longo demais e foi truncado no prompt.',
  handoff_retried: 'O bloco de handoff precisou ser corrigido em uma retomada somente leitura no runner.',
  handoff_unparsed: 'O bloco de handoff não pôde ser lido diretamente no runner e foi encaminhado à plataforma.',
  handoff_normalized: 'O handoff foi normalizado automaticamente pela plataforma.',
  handoff_system_refs_failed: 'Não foi possível levantar arquivos, commits e PR do card; o handoff seguiu sem as referências do sistema.',
  handoff_refs_discarded: 'As referências informadas pelo agente foram descartadas; o handoff seguiu com o texto e as referências do sistema.',
  handoff_note_truncated: 'Notas das referências do agente acima de 200 caracteres foram cortadas.',
  envelope_normalized: 'A saída estruturada foi normalizada automaticamente pela plataforma.',
  skill_not_found: 'Uma skill do cadastro do agente não foi encontrada e não foi aplicada nesta execução.',
  tool_flags_missing: 'O comando personalizado do agente não tem {tool_flags}; as restrições de ferramentas não foram aplicadas.',
  effort_ignored: 'O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI.',
  agent_status_invalid: 'O status informado pelo agente no bloco de handoff é inválido e foi ignorado.',
  handoff_extra_truncated: 'Extras do handoff acima do limite do manifesto foram cortados.',
  handoff_extra_ignored: 'Extras do handoff não declarados no manifesto, ou inválidos, foram ignorados.',
};

/** pt-BR text of a warning code; a code the UI does not know (e.g. stored before it existed) shows as is. */
export function warningText(code: string): string {
  return Object.hasOwn(WARNING_TEXT, code) ? WARNING_TEXT[code as RunWarningCode] : code;
}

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

function shouldIncludePrimaryUsage(run: AgentRun): boolean {
  const fallback = run.fallback;
  if (!fallback?.primary_usage || fallback.primary_usage.state === 'none') return false;
  if (FALLBACK_WITHOUT_SECOND_ATTEMPT.has(fallback.status)) return false;
  if (
    run.usage_record_id &&
    fallback.primary_usage_record_id &&
    run.usage_record_id === fallback.primary_usage_record_id
  ) {
    return false;
  }
  return true;
}

/** Sum of every run of the card (including failed primary fallback attempts without double counting). */
function CardUsageTotal({ runs }: { runs: AgentRun[] }) {
  const usages: RunUsage[] = [];
  for (const run of runs) {
    if (run.usage && run.usage.state !== 'none') usages.push(run.usage);
    if (shouldIncludePrimaryUsage(run)) usages.push(run.fallback!.primary_usage!);
  }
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

const FIELD_LABELS: Record<string, string> = {
  summary: 'resumo',
  decisions: 'decisões',
  pending: 'pendências',
  risks: 'riscos',
  refs: 'referências',
};

/** `extras.notes` reads as `notes` (the manifest's free field); standard names are translated. */
function fieldLabel(name: string): string {
  return FIELD_LABELS[name] ?? name.replace(/^extras\./, '');
}

function fieldList(names: string[]): string {
  return names.length ? names.map(fieldLabel).join(', ') : 'nenhum';
}

function ContextText({ cardId, runId }: { cardId: string; runId: string }) {
  const detail = useQuery({
    queryKey: queryKeys.cardRunContext(cardId, runId),
    queryFn: () => api.getCardRunContext(cardId, runId),
    staleTime: Infinity,
  });
  if (detail.isLoading) return <Muted>Carregando texto do contexto…</Muted>;
  if (detail.isError) {
    return (
      <Notice $tone="danger" role="alert">
        {errorMessage(detail.error)}
      </Notice>
    );
  }
  return (
    <CodeBlock data-testid="run-context-text" $maxHeight={360} $wrap>
      {detail.data?.context_text || '(contexto vazio)'}
    </CodeBlock>
  );
}

/** What the run received (epic 04edd5a0, D9): origins and versions, fields, size and the exact variable text on demand. */
function RunContextSummaryBlock({ run, context }: { run: AgentRun; context: RunContextSummary }) {
  const { fields_report: fields } = context;
  const origins = context.consumed.map((source) => {
    const agent = source.agent_name ?? 'agente removido';
    return source.agent_version != null ? `${agent} (v${source.agent_version})` : agent;
  });
  return (
    <Stack $gap={1} data-testid="run-context">
      <Muted data-testid="run-context-origins">
        Contexto recebido de: {origins.length ? origins.join(', ') : 'nenhuma origem'}
      </Muted>
      <Muted data-testid="run-context-fields">
        Campos recebidos: {fieldList(fields.received)} · ausentes esperados: {fieldList(fields.missing)} · ausentes não
        esperados: {fieldList(fields.missing_unexpected)} · cortados: {fields.truncated ? 'sim' : 'não'}
      </Muted>
      <Muted data-testid="run-context-chars">Tamanho total: {context.total_chars} caracteres</Muted>
      {context.warnings.map((w, i) => (
        <Notice key={i} $tone="warning" role="status" icon={<AlertTriangle size={13} />}>
          {w.detail || w.code}
        </Notice>
      ))}
      <Collapsible label="Texto do contexto">
        <ContextText cardId={run.card_id!} runId={run.id} />
      </Collapsible>
    </Stack>
  );
}

function RunContext({ run }: { run: AgentRun }) {
  // Epic runs have no registry of their own: only card runs show the block.
  if (!run.card_id) return null;
  if (!run.context) return <Muted data-testid="run-context-missing">sem registro do contexto</Muted>;
  return <RunContextSummaryBlock run={run} context={run.context} />;
}

function RunStep({ run, showUsage, projectId }: { run: AgentRun; showUsage: boolean; projectId?: string }) {
  const { agent_snapshot: agent } = run;
  return (
    <InsetCard as="li" $gap={2} $radius="sm" $padding={2} data-testid={`run-step-${run.step_index}`}>
      <Row $gap={2}>
        <strong>
          {run.step_index + 1}.{' '}
          {projectId ? (
            <AgentEditLink variant="inline" projectId={projectId} agentId={run.agent_id} name={agent.name} />
          ) : (
            agent.name
          )}
        </strong>
        <Muted>v{agent.version}</Muted>
        {agent.effort != null && <HarnessBadge title="Esforço registrado no snapshot">{agent.effort}</HarnessBadge>}
        {agent.can_write && <CanWriteBadge />}
        <Status $status={run.status} data-status={run.status}>
          {RUN_STATUS_LABELS[run.status]}
        </Status>
      </Row>
      {run.fallback && <FallbackNotice fallback={run.fallback} />}
      {run.warnings.map((w, i) => (
        <Notice key={i} $tone="warning" role="status" icon={<AlertTriangle size={13} />}>
          {warningText(w.code)} {w.detail && <Muted>({w.detail})</Muted>}
        </Notice>
      ))}
      <RunContext run={run} />
      {showUsage && run.usage && <RunUsageLine usage={run.usage} />}
      {showUsage && projectId && run.usage_record_id && (
        <Link to={usageCallPath(projectId, run.usage_record_id)}>Ver chamada em Consumo</Link>
      )}
      {run.error && <ErrorText>{run.error}</ErrorText>}
      {run.skills_called.length > 0 && <Muted>Skills chamadas: {run.skills_called.join(', ')}</Muted>}
      {run.fallback && (
        <PrimaryAttemptSection
          fallback={run.fallback}
          showUsage={showUsage}
          projectId={projectId}
          logs={
            run.card_id
              ? {
                  queryKey: queryKeys.cardRunFallbackLogs(run.card_id, run.id),
                  load: () => api.getCardRunFallbackLogs(run.card_id!, run.id),
                }
              : undefined
          }
        />
      )}
      {run.status === 'success' || run.output ? (
        <Collapsible label="Resposta">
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
  if (error) return <ErrorText role="alert">{errorMessage(error)}</ErrorText>;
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
