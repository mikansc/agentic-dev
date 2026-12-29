import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ChevronDown, ChevronRight } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { usageCallPath } from '../../routes/paths';
import { errorMessage } from '../../services/api';
import type {
  AgentRunFallback,
  FallbackLogs,
  FallbackReasonCode,
  FallbackStatus,
  IdeaMessage,
  IdeaTurnFallback,
  RunUsage,
} from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { Badge, Button, CodeBlock, ErrorText, Muted, Notice, Row, Stack, Text } from '../ui';

// Shared presentation of a step that fell back to another model: the run list of a card and the Tarefas tab of
// an epic show the same notice, consumption, original error and on-demand logs (epic 3d2a411e, D7).

const USAGE_TAGS: Partial<Record<RunUsage['state'], string>> = { partial: 'consumo parcial', none: 'sem dados de uso' };

export const runTokens = (u: RunUsage) => u.input_tokens + u.output_tokens + u.cache_read_tokens + u.cache_write_tokens;

/** `US$ 0,42 · 9,8 mil tokens`, with the breakdown and models in the tooltip (feature 020). */
export function RunUsageLine({ usage }: { usage: RunUsage }) {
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

const FALLBACK_REASON_LABELS: Record<FallbackReasonCode, string> = {
  quota_or_rate_limit: 'Limite de uso ou cota esgotada no provedor',
  model_unavailable_or_no_access: 'Modelo indisponível ou sem acesso autorizado',
  auth_invalid_or_expired: 'Credencial ou login inválido ou expirado no provedor',
  provider_or_model_unavailable: 'Provedor ou modelo temporariamente indisponível ou com timeout',
};

export const FALLBACK_WITHOUT_SECOND_ATTEMPT = new Set<FallbackStatus>([
  'unavailable_harness',
  'profile_unavailable',
  'outdated_runner',
]);

function normalizeFallbackReason(fallback: AgentRunFallback): string {
  const candidates = [
    fallback.reason_summary,
    fallback.reason_code ? FALLBACK_REASON_LABELS[fallback.reason_code] : null,
    fallback.primary_error,
  ];
  for (const candidate of candidates) {
    const normalized = candidate?.trim().replace(/\.+$/, '').trim();
    if (normalized) return normalized;
  }
  return 'motivo não informado';
}

export function fallbackMessage(fallback: AgentRunFallback): string {
  const primary = fallback.primary_model || 'modelo padrão da ferramenta';
  const reason = normalizeFallbackReason(fallback);
  const fallbackModel = fallback.title || fallback.model || fallback.harness || 'modelo de fallback';

  switch (fallback.status) {
    case 'success':
      return `Modelo principal (${primary}) falhou (${reason}). Executado com fallback para ${fallbackModel}.`;
    case 'failed':
      return `Modelo principal (${primary}) falhou (${reason}). O fallback para ${fallbackModel} também falhou${fallback.error ? `: ${fallback.error}` : '.'}`;
    case 'cancelled':
      return `Modelo principal (${primary}) falhou (${reason}). A tentativa de fallback para ${fallbackModel} foi cancelada.`;
    case 'unavailable_harness':
      return `Modelo principal (${primary}) falhou (${reason}). Fallback para ${fallbackModel} indisponível neste runner (ferramenta não instalada).`;
    case 'profile_unavailable':
      return `Modelo principal (${primary}) falhou (${reason}). Fallback para ${fallbackModel} indisponível (perfil do provedor inacessível).`;
    case 'outdated_runner':
      return `Modelo principal (${primary}) falhou (${reason}). Fallback para ${fallbackModel} não executado porque o runner está desatualizado.`;
  }
}

/** The notice of a run that triggered fallback: warning when the fallback answered, danger otherwise. */
export function FallbackNotice({ fallback }: { fallback: AgentRunFallback }) {
  return (
    <Notice
      data-testid="fallback-notice"
      data-fallback-status={fallback.status}
      $tone={fallback.status === 'success' ? 'warning' : 'danger'}
      icon={<AlertTriangle size={13} />}
    >
      {fallbackMessage(fallback)}
    </Notice>
  );
}

/** Where the failed primary attempt's logs come from: the key they are cached under and the request that reads them. */
export interface PrimaryLogsSource {
  queryKey: readonly unknown[];
  load: () => Promise<FallbackLogs>;
}

function PrimaryAttemptLogs({ source }: { source: PrimaryLogsSource }) {
  const logs = useQuery({ queryKey: source.queryKey, queryFn: source.load, staleTime: Infinity });
  if (logs.isLoading) return <Muted>Carregando logs da tentativa principal…</Muted>;
  if (logs.isError) {
    return (
      <Notice
        $tone="danger"
        role="alert"
        action={
          <Button type="button" $size="sm" onClick={() => void logs.refetch()} disabled={logs.isFetching}>
            Tentar novamente
          </Button>
        }
      >
        {errorMessage(logs.error)}
      </Notice>
    );
  }
  if (!logs.data) return null;
  return (
    <Stack $gap={1}>
      <CodeBlock data-testid="fallback-primary-logs" $maxHeight={360} $wrap>
        {logs.data.logs || '(sem logs)'}
      </CodeBlock>
      {logs.data.truncated && <Muted>Logs truncados nos últimos 256 KB.</Muted>}
    </Stack>
  );
}

/** Mounted only when the collapsible section is open, so fallback logs load lazily on demand (D13). */
function PrimaryAttemptDetails({
  fallback,
  showUsage,
  projectId,
  logs,
}: {
  fallback: AgentRunFallback;
  showUsage: boolean;
  projectId?: string;
  logs?: PrimaryLogsSource;
}) {
  return (
    <Stack $gap={2} data-testid="fallback-primary-details">
      {showUsage && fallback.primary_usage && <RunUsageLine usage={fallback.primary_usage} />}
      {showUsage && projectId && fallback.primary_usage_record_id && (
        <Link to={usageCallPath(projectId, fallback.primary_usage_record_id)}>Ver chamada em Consumo</Link>
      )}
      {fallback.primary_error && <ErrorText>{fallback.primary_error}</ErrorText>}
      {logs && fallback.primary_logs_available ? (
        <PrimaryAttemptLogs source={logs} />
      ) : (
        <Muted>Logs da tentativa principal não estão disponíveis.</Muted>
      )}
    </Stack>
  );
}

export function Collapsible({
  label,
  children,
  initiallyOpen = false,
}: {
  label: string;
  children: React.ReactNode;
  initiallyOpen?: boolean;
}) {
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

/** Collapsible **Tentativa principal (falhou)**: consumption, link to Consumo, original error and logs on demand. */
export function PrimaryAttemptSection({
  fallback,
  showUsage,
  projectId,
  logs,
}: {
  fallback: AgentRunFallback;
  showUsage: boolean;
  projectId?: string;
  logs?: PrimaryLogsSource;
}) {
  return (
    <Collapsible label="Tentativa principal (falhou)">
      <PrimaryAttemptDetails fallback={fallback} showUsage={showUsage} projectId={projectId} logs={logs} />
    </Collapsible>
  );
}

const FALLBACK_ANCHOR_PRIORITY = (message: IdeaMessage): number | null => {
  if (message.author === 'agent' && (message.kind === 'text' || message.kind === 'questions')) return 1;
  if (message.kind === 'error') return 2;
  if (message.kind === 'prd_status') return 3;
  if (message.author === 'user' && message.state === 'interrupted') return 4;
  return null;
};

/**
 * Picks a single anchor message per `turn_id` to attach the compact fallback notice:
 * priority is agent text/questions > error > prd_status > interrupted user message.
 */
export function fallbackAnchorMessages(messages: IdeaMessage[]): Map<string, string> {
  const winners = new Map<string, { id: string; rank: number; seq: number }>();
  for (const message of messages) {
    if (!message.turn_id) continue;
    const rank = FALLBACK_ANCHOR_PRIORITY(message);
    if (rank === null) continue;
    const prev = winners.get(message.turn_id);
    if (!prev || rank < prev.rank || (rank === prev.rank && message.seq > prev.seq)) {
      winners.set(message.turn_id, { id: message.id, rank, seq: message.seq });
    }
  }
  return new Map([...winners.entries()].map(([turnId, entry]) => [turnId, entry.id]));
}

/** Maps each winning anchor `message.id` to its turn's `IdeaTurnFallback`. */
export function mapFallbacksToAnchorMessages(
  messages: IdeaMessage[],
  fallbacks: IdeaTurnFallback[] | undefined,
): Map<string, IdeaTurnFallback> {
  const result = new Map<string, IdeaTurnFallback>();
  if (!fallbacks || fallbacks.length === 0) return result;
  const anchors = fallbackAnchorMessages(messages);
  for (const fb of fallbacks) {
    const messageId = anchors.get(fb.turn_id);
    if (messageId) result.set(messageId, fb);
  }
  return result;
}

/**
 * Compact one-line fallback notice for Discover and technical refinement conversations (epic 3d2a411e, D7).
 * Shows primary model, summarized reason and fallback model (or impediment), without tokens/cost or provider
 * restriction notices. Primary-attempt logs are only fetched when the user expands the control.
 */
export function CompactFallbackNotice({
  fallback,
  logs,
}: {
  fallback: AgentRunFallback;
  logs?: PrimaryLogsSource;
}) {
  const [open, setOpen] = useState(false);
  const message = fallbackMessage(fallback);
  return (
    <Stack $gap={1} data-testid="compact-fallback-notice" data-fallback-status={fallback.status}>
      <Notice
        $tone={fallback.status === 'success' ? 'warning' : 'danger'}
        icon={<AlertTriangle size={13} aria-hidden />}
        action={
          <Button
            type="button"
            $variant="ghost"
            $size="sm"
            onClick={() => setOpen((current) => !current)}
            aria-expanded={open}
          >
            {open ? <ChevronDown size={13} aria-hidden /> : <ChevronRight size={13} aria-hidden />} Tentativa principal
          </Button>
        }
      >
        <Text as="div" $size="sm" $truncate title={message}>
          {message}
        </Text>
      </Notice>
      {open && <PrimaryAttemptDetails fallback={fallback} showUsage={false} logs={logs} />}
    </Stack>
  );
}
