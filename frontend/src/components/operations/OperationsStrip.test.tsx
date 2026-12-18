import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeOperationsSummary } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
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
    // Only the changed figure is announced, not the whole region on every poll (FR-013).
    expect(region).toHaveAttribute('aria-atomic', 'false');
    expect(within(region).getByText('3')).toBeInTheDocument();
    expect(within(region).getByText('1')).toBeInTheDocument();
    expect(within(region).getByText('2')).toBeInTheDocument();
    expect(within(region).getByText('184.3k')).toBeInTheDocument();
    expect(within(region).getByText(/em execução/i)).toBeInTheDocument();
  });

  it('reduces the all-zero state to one quiet line (FR-015)', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    renderWithProviders(<OperationsStrip />);
    const region = await screen.findByRole('status', { name: 'Estado operacional' });
    await within(region).findByText('Sem atividade');
    // Only the tokens figure remains a numeric "0"; the three counts collapse to "Sem atividade".
    expect(within(region).getAllByText('0')).toHaveLength(1);
  });

  it('shows a labeled connection state that is not color-only', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    renderWithProviders(<OperationsStrip connected={false} />);
    expect(await screen.findByText('Reconectando…')).toBeInTheDocument();
  });

  it('derives a live connection state from the summary when none is given (R15)', async () => {
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    renderWithProviders(<OperationsStrip />);
    expect(await screen.findByText('Ao vivo')).toBeInTheDocument();
  });

  it('formats token totals compactly', () => {
    expect(formatTokens(0)).toBe('0');
    expect(formatTokens(950)).toBe('950');
    expect(formatTokens(1_500)).toBe('1.5k');
    expect(formatTokens(1_500_000)).toBe('1.5M');
  });
});
