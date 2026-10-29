import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { UsageModelTable } from './UsageModelTable';

const tokens = { input: 1, output: 1, cache_read: 1, cache_write: 1, total: 4 };

describe('UsageModelTable', () => {
  it('lists models with a bar proportional to their cost', () => {
    renderWithProviders(
      <UsageModelTable
        models={[
          { model: 'opus', cost_usd: 2, tokens },
          { model: 'haiku', cost_usd: 0.5, tokens },
        ]}
      />,
    );
    expect(screen.getByText('opus')).toBeInTheDocument();
    expect(screen.getAllByTestId('model-share').map((s) => s.dataset.ratio)).toEqual(['1.00', '0.25']);
    expect(screen.getByText('US$ 0,50')).toBeInTheDocument();
  });
});
