import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { makeUsageSummary } from '../../test/usage';
import { MIXED_TOTAL_NOTE } from './labels';
import { UsageCards } from './UsageCards';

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
});
