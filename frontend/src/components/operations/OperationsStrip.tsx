import { useOperationsSummary } from '../../hooks/useOperationsSummary';
import { Panel, Row, StatusDotBadge, Text } from '../ui';

/** Coarse thousand/million formatting so the strip keeps a stable width. */
export function formatTokens(total: number): string {
  if (total >= 1_000_000) return `${(total / 1_000_000).toFixed(1)}M`;
  if (total >= 1_000) return `${(total / 1_000).toFixed(1)}k`;
  return String(total);
}

interface Props {
  /** Scope the summary to one project; omitted = the whole instance. */
  projectId?: string;
  /** Real-time connection state; `undefined` on surfaces that do not own it. */
  connected?: boolean;
  /** `true` renders the roomier panel variant used on the home. */
  panel?: boolean;
}

/**
 * The shell's operating picture (feature 037): jobs running / queued / failed and tokens today, plus
 * the live connection state. A single coalesced polite region so screen readers announce changes
 * without flooding on every poll. Tones are semantic only (never decoration).
 */
export function OperationsStrip({ projectId, connected, panel = false }: Props) {
  const summary = useOperationsSummary(projectId);
  const { data } = summary;
  const counts = data?.counts ?? { running: 0, queued: 0, failed: 0 };
  const tokens = data?.tokens_today?.total ?? 0;
  // On surfaces without a project socket (the home), derive the connection from the summary poll itself
  // (research R15), so no surface shows a connection state while another omits it.
  const connection = connected ?? (summary.isError ? false : data !== undefined ? true : undefined);
  // Reduce non-actionable content: an all-zero board reads as one quiet line, not three loud zeros (FR-015).
  const idle = counts.running === 0 && counts.queued === 0 && counts.failed === 0;

  const regionProps = {
    role: 'status' as const,
    'aria-live': 'polite' as const,
    'aria-atomic': false,
    'aria-label': 'Estado operacional',
  };

  const content = (
    <>
      {idle ? (
        <StatusDotBadge $tone="neutral">Sem atividade</StatusDotBadge>
      ) : (
        <>
          <StatusDotBadge $tone={counts.running > 0 ? 'info' : 'neutral'} $pulse={counts.running > 0}>
            <Text $size="base" $weight={600} $numeric>
              {counts.running}
            </Text>
            &nbsp;em execução
          </StatusDotBadge>
          <StatusDotBadge $tone={counts.queued > 0 ? 'warning' : 'neutral'}>
            <Text $size="base" $weight={600} $numeric>
              {counts.queued}
            </Text>
            &nbsp;na fila
          </StatusDotBadge>
          <StatusDotBadge $tone={counts.failed > 0 ? 'danger' : 'neutral'}>
            <Text $size="base" $weight={600} $numeric>
              {counts.failed}
            </Text>
            &nbsp;com falha
          </StatusDotBadge>
        </>
      )}
      <Row $gap={1} $align="center" $wrap={false}>
        <Text $size="base" $weight={600} $numeric>
          {formatTokens(tokens)}
        </Text>
        <Text $size="xs" $tone="muted">
          tokens hoje
        </Text>
      </Row>
      {connection !== undefined && (
        <StatusDotBadge $tone={connection ? 'success' : 'warning'}>
          {connection ? 'Ao vivo' : 'Reconectando…'}
        </StatusDotBadge>
      )}
    </>
  );

  if (panel) {
    return (
      <Panel $padding={4} {...regionProps}>
        <Row $gap={5} $align="center">
          {content}
        </Row>
      </Panel>
    );
  }

  return (
    <Row $gap={3} $align="center" {...regionProps}>
      {content}
    </Row>
  );
}
