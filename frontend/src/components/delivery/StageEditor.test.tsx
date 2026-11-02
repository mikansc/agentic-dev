import { screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import type { Delivery, Stage, StageStatus } from '../../types/api';
import { StageEditor } from './StageEditor';

function stage(status: StageStatus): Stage {
  return { id: 's1', phase: 'discovery', status, content: 'texto', artifacts: {}, updated_at: '' };
}

const delivery = { id: 'd1', project_id: 'p1', phase: 'discovery', stages: [], cards: [] } as unknown as Delivery;

function setup(status: StageStatus) {
  vi.spyOn(api, 'getPhases').mockRejectedValue(new Error('not needed'));
  vi.spyOn(api, 'getStageRuns').mockResolvedValue([]);
  renderWithProviders(<StageEditor delivery={delivery} stage={stage(status)} editable />);
}

// A phase sent to run while every runner slot is busy waits in the project queue (feature 028).
describe('StageEditor waiting for a runner slot', () => {
  afterEach(() => vi.restoreAllMocks());

  it('locks the editor like a running phase and shows the queue position', async () => {
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({
      items: [
        { kind: 'card', card_id: 'c1', board_id: 'b1', position: 1 },
        { kind: 'stage', delivery_id: 'd1', phase: 'discovery', position: 2 },
      ],
    });
    setup('waiting_slot');

    const notice = await screen.findByText('Aguardando vaga — posição 2 na fila');
    expect(notice).toHaveAttribute('title', expect.stringContaining('Todas as vagas de execução do runner'));
    expect(screen.getByRole('textbox', { name: /Artefato/ })).toHaveAttribute('readonly');
    expect(screen.getByRole('button', { name: /Executar agentes/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /Aprovar/ })).toBeDisabled();
  });

  it('shows "Aguardando vaga" while the position is unknown', async () => {
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    setup('waiting_slot');
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(/^Aguardando vaga$/));
  });

  it('keeps a draft phase editable', () => {
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    setup('draft');
    expect(screen.getByRole('textbox', { name: /Artefato/ })).not.toHaveAttribute('readonly');
    expect(screen.getByRole('button', { name: /Executar agentes/ })).toBeEnabled();
    expect(screen.queryByText(/Aguardando vaga/)).not.toBeInTheDocument();
  });
});
