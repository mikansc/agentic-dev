import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { COLUMN_NOUN, PhaseCardRow, type RowItem } from './PhaseCardRow';

const item = (key: string, fixed: boolean, overrides: Partial<RowItem> = {}): RowItem => ({
  key,
  name: key,
  description: null,
  position: 0,
  fixed,
  agent_count: 0,
  ...overrides,
});

function setup(phases: RowItem[]) {
  renderWithProviders(
    <PhaseCardRow
      phases={phases}
      noun={COLUMN_NOUN}
      disabledStructure={false}
      pendingKeys={new Set()}
      stepsByKey={{}}
      agents={[]}
      onEdit={vi.fn()}
      onRemove={vi.fn()}
      onMove={vi.fn()}
      onStepsChange={vi.fn()}
      onOpenAgents={vi.fn()}
    />,
  );
}

const card = (key: string) => within(screen.getByTestId(`phase-card-${key}`));

describe('PhaseCardRow drag handle', () => {
  it('exposes the reorder handle on free columns only', () => {
    setup([item('backlog', true), item('doing', false), item('done', true)]);
    const handle = card('doing').getByRole('button', { name: 'Reordenar doing' });
    expect(handle).toHaveAttribute('aria-disabled', 'false');
    expect(card('backlog').queryByRole('button', { name: /Reordenar/ })).not.toBeInTheDocument();
  });

  it('disables the handle when the structure is locked', () => {
    renderWithProviders(
      <PhaseCardRow
        phases={[item('doing', false)]}
        noun={COLUMN_NOUN}
        disabledStructure
        pendingKeys={new Set()}
        stepsByKey={{}}
        agents={[]}
        onEdit={vi.fn()}
        onRemove={vi.fn()}
        onMove={vi.fn()}
        onStepsChange={vi.fn()}
        onOpenAgents={vi.fn()}
      />,
    );
    expect(card('doing').getByRole('button', { name: 'Reordenar doing' })).toHaveAttribute('aria-disabled', 'true');
  });
});
