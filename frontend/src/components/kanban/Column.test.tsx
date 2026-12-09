import { DndContext } from '@dnd-kit/core';
import { screen } from '@testing-library/react';
import { makeBoardColumns, makeCard, renderWithProviders } from '../../test/utils';
import type { PipelineStep } from '../../types/api';
import { Column } from './Column';

function step(name: string): PipelineStep {
  return { agent_id: name, chain_previous: false, agent: { name, model: null, skills: [], can_write: false } };
}

function renderColumn(props: { cards?: Parameters<typeof Column>[0]['cards']; steps?: PipelineStep[] }) {
  const column = { ...makeBoardColumns().columns[2]!, auto_advance: true };
  return renderWithProviders(
    <DndContext>
      <Column column={column} cards={props.cards ?? []} steps={props.steps ?? []} onOpenCard={() => {}} />
    </DndContext>,
    { route: '/' },
  );
}

describe('Column', () => {
  it('shows the agent chain and auto-advance inline, without hover', () => {
    renderColumn({ steps: [step('Planner'), step('Coder')] });
    expect(screen.getByTestId('pipeline-agents')).toHaveTextContent('Planner → Coder');
    expect(screen.getByTestId('pipeline-auto-advance')).toHaveTextContent('Auto-avanço');
    // Functional micro-text stays at the 11px floor (FR-014).
    expect(getComputedStyle(screen.getByTestId('pipeline-agents')).fontSize).toBe('11px');
  });

  it('shows an intentional empty state with no cards', () => {
    renderColumn({});
    expect(screen.getByText('Sem cards')).toBeInTheDocument();
  });

  it('lists the cards when present, with no empty hint', () => {
    renderColumn({ cards: [makeCard({ id: 'c1', title: 'Add login' })] });
    expect(screen.getByText('Add login')).toBeInTheDocument();
    expect(screen.queryByText('Sem cards')).not.toBeInTheDocument();
  });
});
