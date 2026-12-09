import styled, { css } from 'styled-components';
import { useOperationsSummary } from '../../hooks/useOperationsSummary';
import { StatusDotBadge } from '../ui';

const Strip = styled.div<{ $panel?: boolean }>`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(3)};
  min-width: 0;
  font-variant-numeric: tabular-nums;
  ${({ $panel, theme }) =>
    $panel &&
    css`
      gap: ${theme.space(5)};
      padding: ${theme.space(3)} ${theme.space(4)};
      border: 1px solid ${theme.colors.border};
      border-radius: ${theme.radii.md};
      background: ${theme.colors.surface};
    `}
`;

/** The figure inside each indicator: bigger than the label, monospaced digits via the parent. */
const Value = styled.span`
  font-size: ${({ theme }) => theme.fontSize.base};
  font-weight: 600;
  color: ${({ theme }) => theme.colors.text};
`;

const Tokens = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: ${({ theme }) => theme.fontSize.xs};
  color: ${({ theme }) => theme.colors.textMuted};
`;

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

  return (
    <Strip $panel={panel} role="status" aria-live="polite" aria-atomic="false" aria-label="Estado operacional">
      {idle ? (
        <StatusDotBadge $tone="neutral">Sem atividade</StatusDotBadge>
      ) : (
        <>
          <StatusDotBadge $tone={counts.running > 0 ? 'info' : 'neutral'} $pulse={counts.running > 0}>
            <Value>{counts.running}</Value>&nbsp;em execução
          </StatusDotBadge>
          <StatusDotBadge $tone={counts.queued > 0 ? 'warning' : 'neutral'}>
            <Value>{counts.queued}</Value>&nbsp;na fila
          </StatusDotBadge>
          <StatusDotBadge $tone={counts.failed > 0 ? 'danger' : 'neutral'}>
            <Value>{counts.failed}</Value>&nbsp;com falha
          </StatusDotBadge>
        </>
      )}
      <Tokens>
        <Value>{formatTokens(tokens)}</Value> tokens hoje
      </Tokens>
      {connection !== undefined && (
        <StatusDotBadge $tone={connection ? 'success' : 'warning'}>
          {connection ? 'Ao vivo' : 'Reconectando…'}
        </StatusDotBadge>
      )}
    </Strip>
  );
}
