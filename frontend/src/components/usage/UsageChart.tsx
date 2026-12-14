import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import styled, { useTheme } from 'styled-components';
import { Panel, SectionHeader, SegmentedControl } from '../../components/ui';
import type { UsageAgentRow, UsageGranularity, UsageSummary } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { OTHERS_KEY, OTHERS_LABEL, agentLabel } from './labels';

type Metric = 'cost_usd' | 'tokens';

function bucketLabel(start: string, granularity: UsageGranularity): string {
  const [year = '', month = '', day = ''] = start.split('-');
  if (granularity === 'month') {
    const name = new Date(Number(year), Number(month) - 1, 1).toLocaleString('pt-BR', { month: 'short' });
    return `${name.replace('.', '')}/${year.slice(2)}`;
  }
  return granularity === 'week' ? `sem. ${day}/${month}` : `${day}/${month}`;
}

const ChartContainer = styled.div`
  width: 100%;
  height: 280px;
`;

/** Cost (or tokens) per day, week or month, stacked by the period's top five agents plus "Outros". */
export default function UsageChart({ summary }: { summary: UsageSummary }) {
  const theme = useTheme();
  const [metric, setMetric] = useState<Metric>('cost_usd');
  const palette = theme.chart.series;
  const byKey = new Map<string, UsageAgentRow>(summary.agents.map((a) => [a.key, a]));
  const label = (key: string) => (key === OTHERS_KEY ? OTHERS_LABEL : byKey.has(key) ? agentLabel(byKey.get(key)!) : key);
  const data = summary.series.buckets.map((b) => ({
    label: bucketLabel(b.start, summary.range.granularity),
    ...Object.fromEntries(summary.series.series_keys.map((k) => [k, b[metric][k] ?? 0])),
  }));
  const format = (value: number) => (metric === 'cost_usd' ? formatUsd(value) : formatTokens(value));

  return (
    <Panel aria-label="Consumo no período">
      <SectionHeader
        title={`${metric === 'cost_usd' ? 'Custo estimado' : 'Tokens'} por agente`}
        actions={
          <SegmentedControl
            aria-label="Métrica do gráfico"
            value={metric}
            onChange={(value) => setMetric(value as Metric)}
            options={[
              { value: 'cost_usd', label: 'Custo' },
              { value: 'tokens', label: 'Tokens' },
            ]}
          />
        }
      />
      <ChartContainer>
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 16, right: 8, left: 8, bottom: 0 }}>
            <CartesianGrid stroke={theme.colors.border} vertical={false} />
            <XAxis dataKey="label" stroke={theme.colors.textMuted} fontSize={12} />
            <YAxis stroke={theme.colors.textMuted} fontSize={12} tickFormatter={format} width={80} />
            <Tooltip
              formatter={(value, name) => [format(Number(value)), label(String(name))]}
              contentStyle={{
                background: theme.colors.surfaceRaised,
                border: `1px solid ${theme.colors.border}`,
                borderRadius: theme.radii.sm,
                boxShadow: theme.shadow,
              }}
              cursor={{ fill: theme.colors.primaryMuted }}
            />
            <Legend formatter={(value) => label(String(value))} />
            {summary.series.series_keys.map((key, i) => (
              <Bar
                key={key}
                dataKey={key}
                stackId="usage"
                fill={key === OTHERS_KEY ? theme.chart.other : palette[i % palette.length]}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </ChartContainer>
    </Panel>
  );
}
