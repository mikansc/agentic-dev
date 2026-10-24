import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { emptyPipeline, makeAgent, renderWithProviders } from '../../test/utils';
import type { Pipeline } from '../../types/api';
import { PipelineSettings } from './PipelineSettings';

const dev = makeAgent({ id: 'dev', name: 'Backend Dev', can_write: true, skills: ['git'] });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

function mockApi(pipeline: Pipeline = emptyPipeline(), agents = [dev, reviewer]) {
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  vi.spyOn(api, 'listAgents').mockResolvedValue(agents);
  return vi.spyOn(api, 'updatePipeline').mockImplementation(async () => pipeline);
}

describe('PipelineSettings', () => {
  it('toggles auto-advance per column', async () => {
    mockApi();
    const updated = emptyPipeline();
    updated.columns.doing = { steps: [], auto_advance: true };
    const toggle = vi.spyOn(api, 'setAutoAdvance').mockResolvedValue(updated);

    renderWithProviders(<PipelineSettings projectId="p1" onOpenAgents={() => {}} />);
    await userEvent.click(await screen.findByLabelText('Auto-advance Doing'));
    expect(toggle).toHaveBeenCalledWith('p1', 'doing', true);
    expect(await screen.findByLabelText('Auto-advance Doing')).toBeChecked();
  });

  it('builds steps by selecting catalog agents, without a prompt field', async () => {
    const save = mockApi();
    renderWithProviders(<PipelineSettings projectId="p1" onOpenAgents={() => {}} />);

    const doing = await screen.findByTestId('pipeline-Doing');
    await userEvent.click(within(doing).getByRole('button', { name: /passo/i }));
    await userEvent.click(within(doing).getByRole('button', { name: /passo/i }));
    expect(screen.queryByLabelText('Prompt')).not.toBeInTheDocument();

    const second = within(doing).getByLabelText('Agente do passo 2');
    expect(within(second).getAllByRole('option').map((o) => o.textContent)).toEqual(['Backend Dev', 'Reviewer']);
    await userEvent.selectOptions(second, 'rev');
    // The writable agent is flagged.
    expect(within(doing).getAllByText('pode gravar')).toHaveLength(1);

    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save).toHaveBeenCalledTimes(1);
    const body = save.mock.calls[0]![1];
    expect(body.columns?.doing?.steps).toEqual([
      { agent_id: 'dev', chain_previous: false },
      { agent_id: 'rev', chain_previous: false },
    ]);
    expect(body.columns?.review?.steps).toEqual([]);
  });

  it('offers chaining from the second step on and sends it', async () => {
    const save = mockApi();
    renderWithProviders(<PipelineSettings projectId="p1" onOpenAgents={() => {}} />);

    const discovery = await screen.findByTestId('pipeline-Discovery');
    const add = within(discovery).getByRole('button', { name: /passo/i });
    await userEvent.click(add);
    await userEvent.click(add);
    expect(within(discovery).queryByLabelText('Usar resposta do passo anterior no passo 1')).not.toBeInTheDocument();
    await userEvent.click(within(discovery).getByLabelText('Usar resposta do passo anterior no passo 2'));

    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save.mock.calls[0]![1].phases?.discovery).toEqual([
      { agent_id: 'dev', chain_previous: false },
      { agent_id: 'dev', chain_previous: true },
    ]);
  });

  it('clears chaining on the step that becomes first', async () => {
    const pipeline = emptyPipeline();
    pipeline.phases.discovery = [
      { agent_id: 'dev', chain_previous: false },
      { agent_id: 'rev', chain_previous: true },
    ];
    const save = mockApi(pipeline);
    renderWithProviders(<PipelineSettings projectId="p1" onOpenAgents={() => {}} />);

    const discovery = await screen.findByTestId('pipeline-Discovery');
    await userEvent.click(within(discovery).getByRole('button', { name: 'Remover Backend Dev' }));
    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save.mock.calls[0]![1].phases?.discovery).toEqual([{ agent_id: 'rev', chain_previous: false }]);
  });

  it('shows an empty state pointing to the Agents tab when there are no agents', async () => {
    mockApi(emptyPipeline(), []);
    const openAgents = vi.fn();
    renderWithProviders(<PipelineSettings projectId="p1" onOpenAgents={openAgents} />);

    await userEvent.click(await screen.findByRole('button', { name: /cadastrar agente/i }));
    expect(openAgents).toHaveBeenCalled();
    expect(screen.queryByTestId('pipeline-Doing')).not.toBeInTheDocument();
  });
});
