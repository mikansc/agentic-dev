import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { emptyPipeline, renderWithProviders } from '../../test/utils';
import { PipelineSettings } from './PipelineSettings';

describe('PipelineSettings', () => {
  it('toggles auto-advance per column', async () => {
    vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
    const updated = emptyPipeline();
    updated.columns.doing = { agents: [], auto_advance: true };
    const toggle = vi.spyOn(api, 'setAutoAdvance').mockResolvedValue(updated);

    renderWithProviders(<PipelineSettings projectId="p1" />);
    await userEvent.click(await screen.findByLabelText('Auto-advance Doing'));
    expect(toggle).toHaveBeenCalledWith('p1', 'doing', true);
    expect(await screen.findByLabelText('Auto-advance Doing')).toBeChecked();
  });

  it('adds an agent and saves the ordered pipeline', async () => {
    vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
    const save = vi.spyOn(api, 'updatePipeline').mockImplementation(async (_id, body) => ({ ...emptyPipeline(), ...body }) as never);
    renderWithProviders(<PipelineSettings projectId="p1" />);

    const doing = await screen.findByTestId('pipeline-Doing');
    await userEvent.click(doing.querySelector('button:last-of-type') as HTMLElement);
    const saveButton = screen.getByRole('button', { name: /salvar pipeline/i });
    expect(saveButton).toBeDisabled(); // unnamed agent is invalid
    await userEvent.type(screen.getAllByLabelText('Nome')[0]!, 'Backend Dev');
    await userEvent.click(saveButton);

    expect(save).toHaveBeenCalledTimes(1);
    const body = save.mock.calls[0]![1];
    expect(body.columns?.doing.agents).toEqual([{ name: 'Backend Dev', prompt: '', skills: [] }]);
    expect(body.columns?.review.agents).toEqual([]);
  });
});
