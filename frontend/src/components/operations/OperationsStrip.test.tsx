import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeOperationsSummary, renderWithProviders } from '../../test/utils';
import { formatTokens, OperationsStrip } from './OperationsStrip';

describe('OperationsStrip', () => {
  afterEach(() => vi.restoreAllMocks());

  it('renders the four figures in a single status region', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(
      makeOperationsSummary({
        counts: { running: 3, queued: 1, failed: 2 },
        tokens_today: { total: 184_320, cost_usd: 1.4 },
      }),
    );
    renderWithProviders(<OperationsStrip />);
    const region = await screen.findByRole('status', { name: 'Estado operacional' });
    await within(region).findByText('184.3k');
    expect(within(region).getByText('3')).toBeInTheDocument();
    expect(within(region).getByText('1')).toBeInTheDocument();
    expect(within(region).getByText('2')).toBeInTheDocument();
    expect(within(region).getByText('184.3k')).toBeInTheDocument();
    expect(within(region).getByText(/em execução/i)).toBeInTheDocument();
  });

  it('renders the calm zero state with no activity', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    renderWithProviders(<OperationsStrip />);
    const region = await screen.findByRole('status', { name: 'Estado operacional' });
    await within(region).findByText(/em execução/i);
    // running, queued, failed and tokens today all read zero.
    expect(within(region).getAllByText('0')).toHaveLength(4);
  });

  it('shows a labeled connection state that is not color-only', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    renderWithProviders(<OperationsStrip connected={false} />);
    expect(await screen.findByText('Reconectando…')).toBeInTheDocument();
  });

  it('formats token totals compactly', () => {
    expect(formatTokens(0)).toBe('0');
    expect(formatTokens(950)).toBe('950');
    expect(formatTokens(1_500)).toBe('1.5k');
    expect(formatTokens(1_500_000)).toBe('1.5M');
  });
});
