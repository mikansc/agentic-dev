import { screen } from '@testing-library/react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeUsageSummary } from '../../test/usage';
import { ESTIMATE_HINT, MIXED_TOTAL_NOTE } from './labels';
import { UsageCards } from './UsageCards';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('UsageCards', () => {
  it('shows a note under the total when CLI and calculated costs are mixed', () => {
    const { totals } = makeUsageSummary();
    renderWithProviders(<UsageCards totals={{ ...totals, mixed_cost_sources: true }} />);
    expect(screen.getByText(MIXED_TOTAL_NOTE)).toBeInTheDocument();
  });

  it('shows no note when the flag is false', () => {
    const { totals } = makeUsageSummary();
    renderWithProviders(<UsageCards totals={{ ...totals, mixed_cost_sources: false }} />);
    expect(screen.queryByText(MIXED_TOTAL_NOTE)).not.toBeInTheDocument();
  });

  it('shows no note when the flag is absent (older servers)', () => {
    const { totals } = makeUsageSummary();
    renderWithProviders(<UsageCards totals={totals} />);
    expect(screen.queryByText(MIXED_TOTAL_NOTE)).not.toBeInTheDocument();
  });

  it('explains the estimate with the Tooltip instead of a native title', async () => {
    const { totals } = makeUsageSummary();
    renderWithProviders(<UsageCards totals={totals} />);

    const icon = screen.getAllByRole('img', { name: ESTIMATE_HINT })[0]!;
    expect(icon).not.toHaveAttribute('title');

    await user.hover(icon);
    const tooltip = await screen.findByRole('tooltip');
    expect(tooltip).toHaveTextContent(ESTIMATE_HINT);
    expect(tooltip).toHaveTextContent(/no Codex, tokens em cache são cobrados como entrada/);
  });
});
