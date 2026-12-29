import { screen, within } from '@testing-library/react';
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
    expect(screen.getByRole('region', { name: 'Consumo por modelo' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Modelo' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Tokens' })).toBeInTheDocument();
    expect(screen.getAllByTestId('model-share').map((s) => s.dataset.ratio)).toEqual(['1.00', '0.25']);
    expect(screen.getByText('US$ 0,50')).toBeInTheDocument();
  });

  it('labels calculated and mixed costs and leaves CLI costs unlabeled', () => {
    renderWithProviders(
      <UsageModelTable
        models={[
          { model: 'cli-model', cost_usd: 2, tokens, cost_source: 'cli' },
          { model: 'glm', cost_usd: 1, tokens, cost_source: 'calculated' },
          { model: 'mix', cost_usd: 1, tokens, cost_source: 'mixed' },
          { model: 'legacy', cost_usd: 1, tokens },
        ]}
      />,
    );
    const rowOf = (name: string) => screen.getByText(name).closest('tr') as HTMLElement;
    expect(within(rowOf('glm')).getByText('calculado')).toBeInTheDocument();
    expect(within(rowOf('mix')).getByText('calculado')).toBeInTheDocument();
    expect(within(rowOf('cli-model')).queryByText('calculado')).not.toBeInTheDocument();
    expect(within(rowOf('legacy')).queryByText('calculado')).not.toBeInTheDocument();
  });

  it('groups Codex and Claude models separately without adding a harness column', () => {
    renderWithProviders(
      <UsageModelTable
        models={[
          { model: 'gpt-5-codex', cost_usd: 11, tokens, cost_source: 'calculated' },
          { model: 'gpt-5-codex-unpriced', cost_usd: null, tokens, cost_source: null },
          { model: 'claude-sonnet-4-5', cost_usd: 5, tokens, cost_source: 'cli' },
        ]}
      />,
    );
    const rowOf = (name: string) => screen.getByText(name).closest('tr') as HTMLElement;
    expect(within(rowOf('gpt-5-codex')).getByText('calculado')).toBeInTheDocument();
    expect(within(rowOf('gpt-5-codex-unpriced')).getByText('—')).toBeInTheDocument();
    expect(within(rowOf('claude-sonnet-4-5')).queryByText('calculado')).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: /ferramenta|harness/i })).not.toBeInTheDocument();
  });
});
