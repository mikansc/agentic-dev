import { Info } from 'lucide-react';
import styled from 'styled-components';
import { Muted } from '../../components/ui';
import type { UsageTotals } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { ESTIMATE_HINT, ESTIMATE_LABEL, MIXED_TOTAL_NOTE } from './labels';

const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
`;

const Card = styled.section`
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  padding: ${({ theme }) => theme.space(4)};
  display: flex;
  flex-direction: column;
  gap: 6px;
  h2 { margin: 0; font-size: 12px; font-weight: 500; color: ${({ theme }) => theme.colors.textMuted}; display: flex; align-items: center; gap: 4px; }
  strong {
    font-size: ${({ theme }) => theme.fontSize['2xl']};
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }
`;

const Hint = styled.span`
  display: inline-flex;
  cursor: help;
`;

/** Marks a dollar value as an estimate; the native tooltip explains why. */
export function EstimateHint() {
  return (
    <Hint role="img" aria-label={ESTIMATE_HINT} title={ESTIMATE_HINT}>
      <Info size={12} aria-hidden />
    </Hint>
  );
}

export function UsageCards({ totals }: { totals: UsageTotals }) {
  const { tokens } = totals;
  return (
    <Grid>
      <Card aria-label="Custo estimado">
        <h2>
          Custo estimado <EstimateHint />
        </h2>
        <strong>{formatUsd(totals.cost_usd ?? 0)}</strong>
        <Muted>{ESTIMATE_LABEL}</Muted>
        {totals.mixed_cost_sources && <Muted>{MIXED_TOTAL_NOTE}</Muted>}
      </Card>
      <Card aria-label="Tokens">
        <h2>Tokens</h2>
        <strong>{formatTokens(tokens.total)}</strong>
        <Muted>
          input {formatTokens(tokens.input)} · output {formatTokens(tokens.output)} · cache read{' '}
          {formatTokens(tokens.cache_read)} · cache write {formatTokens(tokens.cache_write)}
        </Muted>
      </Card>
      <Card aria-label="Runs">
        <h2>Runs</h2>
        <strong>{totals.runs}</strong>
        <Muted>{totals.runs_with_cost} com custo conhecido</Muted>
      </Card>
      <Card aria-label="Custo médio por run">
        <h2>
          Custo médio por run <EstimateHint />
        </h2>
        <strong>{formatUsd(totals.avg_cost_per_run)}</strong>
        <Muted>{ESTIMATE_LABEL}</Muted>
      </Card>
    </Grid>
  );
}
