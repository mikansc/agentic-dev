import { DndContext } from '@dnd-kit/core';
import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { makeBoardColumns, makeCard, makeMe } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { PipelineStep } from '../../types/api';
import { Column } from './Column';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
});
afterEach(() => vi.restoreAllMocks());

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
  it('shows the agent chain and auto-advance as icons named for assistive tech', () => {
    renderColumn({ steps: [step('Planner'), step('Coder')] });
    expect(screen.getByTestId('pipeline-agents')).toHaveAccessibleName('Agentes: Planner → Coder');
    expect(screen.getByTestId('pipeline-auto-advance')).toHaveAccessibleName('Auto-avanço');
    expect(screen.queryByText('Auto-avanço')).not.toBeInTheDocument();
  });

  it('reveals the names in a custom tooltip on hover', async () => {
    renderColumn({ steps: [step('Planner'), step('Coder')] });
    await user.hover(screen.getByTestId('pipeline-agents'));
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Agentes: Planner → Coder');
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
