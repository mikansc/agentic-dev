import { Info } from 'lucide-react';
import styled from 'styled-components';
import { Muted, Panel, Row, Text, Tooltip } from '../ui';
import type { UsageTotals } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { ESTIMATE_HINT, ESTIMATE_LABEL, MIXED_TOTAL_NOTE } from './labels';

const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
`;

/** Marks a dollar value as an estimate; the tooltip explains why. */
export function EstimateHint() {
  return (
    <Tooltip content={ESTIMATE_HINT}>
      <span role="img" aria-label={ESTIMATE_HINT}>
        <Info size={12} aria-hidden />
      </span>
    </Tooltip>
  );
}

export function UsageCards({ totals }: { totals: UsageTotals }) {
  const { tokens } = totals;
  return (
    <Grid>
      <Panel aria-label="Custo estimado" $gap={2}>
        <Row $gap={1} $wrap={false}>
          <Text as="h2" $size="sm" $tone="muted" $weight={500} style={{ margin: 0 }}>
            Custo estimado
          </Text>
          <EstimateHint />
        </Row>
        <Text as="strong" $size="base" $weight={700} $numeric>
          {formatUsd(totals.cost_usd ?? 0)}
        </Text>
        <Muted>{ESTIMATE_LABEL}</Muted>
        {totals.mixed_cost_sources && <Muted>{MIXED_TOTAL_NOTE}</Muted>}
      </Panel>
      <Panel aria-label="Tokens" $gap={2}>
        <Text as="h2" $size="sm" $tone="muted" $weight={500} style={{ margin: 0 }}>
          Tokens
        </Text>
        <Text as="strong" $size="base" $weight={700} $numeric>
          {formatTokens(tokens.total)}
        </Text>
        <Muted>
          input {formatTokens(tokens.input)} · output {formatTokens(tokens.output)} · cache read{' '}
          {formatTokens(tokens.cache_read)} · cache write {formatTokens(tokens.cache_write)}
        </Muted>
      </Panel>
      <Panel aria-label="Runs" $gap={2}>
        <Text as="h2" $size="sm" $tone="muted" $weight={500} style={{ margin: 0 }}>
          Runs
        </Text>
        <Text as="strong" $size="base" $weight={700} $numeric>
          {totals.runs}
        </Text>
        <Muted>{totals.runs_with_cost} com custo conhecido</Muted>
      </Panel>
      <Panel aria-label="Custo médio por run" $gap={2}>
        <Row $gap={1} $wrap={false}>
          <Text as="h2" $size="sm" $tone="muted" $weight={500} style={{ margin: 0 }}>
            Custo médio por run
          </Text>
          <EstimateHint />
        </Row>
        <Text as="strong" $size="base" $weight={700} $numeric>
          {formatUsd(totals.avg_cost_per_run)}
        </Text>
        <Muted>{ESTIMATE_LABEL}</Muted>
      </Panel>
    </Grid>
  );
}
