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
const iconNames = (key: string) => card(key).getAllByRole('img').map((img) => img.getAttribute('aria-label'));

describe('PhaseCardRow handoff icons (feature 027)', () => {
  it('shows the produces icon with its tooltip', () => {
    setup([item('backlog', true), item('doing', false, { handoff_produces: true }), item('done', true)]);
    const icon = card('doing').getByRole('img', { name: 'Produz handoff' });
    expect(icon).toHaveAttribute('title', 'Produz handoff');
    expect(card('doing').queryByRole('img', { name: 'Consome handoff' })).not.toBeInTheDocument();
  });

  it('shows the consumes icon with its tooltip', () => {
    setup([item('backlog', true), item('doing', false, { handoff_consumes: true }), item('done', true)]);
    const icon = card('doing').getByRole('img', { name: 'Consome handoff' });
    expect(icon).toHaveAttribute('title', 'Consome handoff');
    expect(card('doing').queryByRole('img', { name: 'Produz handoff' })).not.toBeInTheDocument();
  });

  it('shows neither icon on a column without handoff', () => {
    setup([item('backlog', true), item('doing', false), item('done', true)]);
    expect(card('doing').queryByRole('img', { name: 'Produz handoff' })).not.toBeInTheDocument();
    expect(card('doing').queryByRole('img', { name: 'Consome handoff' })).not.toBeInTheDocument();
  });

  it('puts both icons right after the auto-advance one, on free and fixed columns', () => {
    const flags = { auto_advance: true, handoff_produces: true, handoff_consumes: true };
    setup([item('backlog', true), item('doing', false, flags), item('done', true, flags)]);
    expect(iconNames('doing')).toEqual(['Avança automaticamente', 'Produz handoff', 'Consome handoff']);
    expect(iconNames('done')).toEqual(['Coluna fixa', 'Avança automaticamente', 'Produz handoff', 'Consome handoff']);
  });
});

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
