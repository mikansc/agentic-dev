import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeProject, renderWithProviders, withProject } from '../../test/utils';
import type { Delivery, Stage } from '../../types/api';
import { StageEditor } from './StageEditor';

function stage(phase: string): Stage {
  return {
    id: `s-${phase}`,
    phase,
    status: 'approved',
    content: '- [ ] A\n- [ ] B\n- [ ] C\n',
    artifacts: {},
    created_at: '',
    updated_at: '',
  } as unknown as Stage;
}

const delivery = { id: 'd1', project_id: 'p1', phase: 'task_breakdown', stages: [], cards: [] } as unknown as Delivery;
const preview = { board: { id: 'b1', prefix: 'DE', name: 'Kanban - Demo' }, card_count: 3 };

// Going to Execution creates the cards on the default board: the UI asks first (feature 026, FR-034).
describe('advance to Execution', () => {
  it('asks with the board name and the number of cards; Cancelar does nothing', async () => {
    vi.spyOn(api, 'getPhases').mockRejectedValue(new Error('not needed'));
    const getPreview = vi.spyOn(api, 'getExecutionPreview').mockResolvedValue(preview);
    const advance = vi.spyOn(api, 'advanceDelivery').mockResolvedValue(delivery);
    renderWithProviders(withProject(<StageEditor delivery={delivery} stage={stage('task_breakdown')} editable />, makeProject()));

    await userEvent.click(screen.getByRole('button', { name: /concluir refinamento/i }));
    expect(getPreview).toHaveBeenCalledWith('p1', 'd1');
    const dialog = await screen.findByRole('dialog', { name: 'Ir para Execução' });
    expect(dialog).toHaveTextContent("Os 3 cards serão criados no quadro 'Kanban - Demo'.");
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(advance).not.toHaveBeenCalled();
  });

  it('advances on confirmation', async () => {
    vi.spyOn(api, 'getPhases').mockRejectedValue(new Error('not needed'));
    vi.spyOn(api, 'getExecutionPreview').mockResolvedValue(preview);
    const advance = vi.spyOn(api, 'advanceDelivery').mockResolvedValue(delivery);
    renderWithProviders(withProject(<StageEditor delivery={delivery} stage={stage('task_breakdown')} editable />, makeProject()));
    await userEvent.click(screen.getByRole('button', { name: /concluir refinamento/i }));
    await userEvent.click(await screen.findByRole('button', { name: 'Ir para Execução' }));
    expect(advance).toHaveBeenCalledWith('p1', 'd1');
  });

  it('advances the other phases without asking', async () => {
    vi.spyOn(api, 'getPhases').mockRejectedValue(new Error('not needed'));
    const getPreview = vi.spyOn(api, 'getExecutionPreview');
    const advance = vi.spyOn(api, 'advanceDelivery').mockResolvedValue(delivery);
    const discovery = { ...delivery, phase: 'discovery' } as Delivery;
    renderWithProviders(withProject(<StageEditor delivery={discovery} stage={stage('discovery')} editable />, makeProject()));
    await userEvent.click(screen.getByRole('button', { name: /próxima fase/i }));
    expect(advance).toHaveBeenCalledWith('p1', 'd1');
    expect(getPreview).not.toHaveBeenCalled();
  });
});
