import { screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeUsageAgent, makeUsageSummary } from '../../test/usage';
import UsageChart from './UsageChart';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

// jsdom has no layout: render Recharts' pieces as plain markup that exposes what the chart receives.
vi.mock('recharts', () => {
  const mock = {
    ResponsiveContainer: ({ children }: { children: ReactNode }) => <div>{children}</div>,
    BarChart: ({ children, data }: { children: ReactNode; data: unknown[] }) => (
      <div data-testid="chart" data-points={JSON.stringify(data)}>
        {children}
      </div>
    ),
    Bar: ({ dataKey }: { dataKey: string }) => <span data-testid="bar">{dataKey}</span>,
    Legend: ({ formatter }: { formatter: (v: string) => string }) => (
      <span data-testid="legend">{['a1', 'others'].map((k) => formatter(k)).join('|')}</span>
    ),
    CartesianGrid: () => null,
    XAxis: () => null,
    YAxis: () => null,
    Tooltip: () => null,
  };
  // The pre-bundled CJS build is imported through its default export.
  return { ...mock, default: mock };
});

describe('UsageChart', () => {
  it('stacks the top agents plus others and switches between cost and tokens', async () => {
    const summary = makeUsageSummary({
      agents: [makeUsageAgent()],
      series: {
        series_keys: ['a1', 'others'],
        buckets: [{ start: '2026-10-01', cost_usd: { a1: 1.5, others: 0.5 }, tokens: { a1: 100, others: 50 } }],
      },
    });
    renderWithProviders(<UsageChart summary={summary} />);
    expect(screen.getByRole('region', { name: 'Consumo no período' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Custo estimado por agente' })).toBeInTheDocument();
    expect(screen.getAllByTestId('bar').map((b) => b.textContent)).toEqual(['a1', 'others']);
    expect(screen.getByTestId('legend')).toHaveTextContent('Implementer · Alpha|Outros');
    const points = () => JSON.parse(screen.getByTestId('chart').dataset.points ?? '[]');
    expect(points()).toEqual([{ label: '01/10', a1: 1.5, others: 0.5 }]);
    await user.click(screen.getByRole('radio', { name: 'Tokens' }));
    expect(screen.getByRole('radio', { name: 'Tokens' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('heading', { level: 2, name: 'Tokens por agente' })).toBeInTheDocument();
    expect(points()).toEqual([{ label: '01/10', a1: 100, others: 50 }]);
  });

  it('labels weeks and months', () => {
    const week = makeUsageSummary({ range: { from: '2026-01-01', to: '2026-06-01', tz: 'UTC', granularity: 'week' } });
    week.series.buckets = [{ start: '2025-12-29', cost_usd: {}, tokens: {} }];
    renderWithProviders(<UsageChart summary={week} />);
    expect(JSON.parse(screen.getByTestId('chart').dataset.points ?? '[]')[0].label).toBe('sem. 29/12');
  });
});
