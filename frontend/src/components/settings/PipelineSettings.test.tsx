import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { PipelinesPage } from '../../pages/PipelinesPage';
import { emptyPipeline, makeAgent, phaseSteps, renderWithProviders, withProject } from '../../test/utils';
import type { Pipeline } from '../../types/api';

const dev = makeAgent({ id: 'dev', name: 'Backend Dev', can_write: true, skills: ['git'] });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

function mockApi(pipeline: Pipeline = emptyPipeline(), agents = [dev, reviewer]) {
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  vi.spyOn(api, 'listAgents').mockResolvedValue(agents);
  return vi.spyOn(api, 'updatePipeline').mockImplementation(async () => pipeline);
}

function renderPage(route = '/projects/p1/pipelines') {
  return renderWithProviders(withProject(<PipelinesPage />), { route, path: '/projects/:projectId/pipelines/:tab?' });
}

const showColumns = () => userEvent.click(screen.getByRole('tab', { name: 'Colunas do Kanban' }));

describe('PipelineSettings', () => {
  it('toggles auto-advance per column', async () => {
    mockApi();
    const updated = emptyPipeline();
    updated.columns.doing = { steps: [], auto_advance: true };
    const toggle = vi.spyOn(api, 'setAutoAdvance').mockResolvedValue(updated);

    renderPage('/projects/p1/pipelines/columns');
    await userEvent.click(await screen.findByLabelText('Auto-advance Doing'));
    expect(toggle).toHaveBeenCalledWith('p1', 'doing', true);
    expect(await screen.findByLabelText('Auto-advance Doing')).toBeChecked();
  });

  it('builds steps by selecting catalog agents, without a prompt field', async () => {
    const save = mockApi();
    renderPage();
    await screen.findByTestId('pipeline-Discovery');
    await showColumns();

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
    renderPage();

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
    phaseSteps(pipeline, 'discovery').push(
      { agent_id: 'dev', chain_previous: false },
      { agent_id: 'rev', chain_previous: true },
    );
    const save = mockApi(pipeline);
    renderPage();

    const discovery = await screen.findByTestId('pipeline-Discovery');
    await userEvent.click(within(discovery).getByRole('button', { name: 'Remover Backend Dev' }));
    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save.mock.calls[0]![1].phases?.discovery).toEqual([{ agent_id: 'rev', chain_previous: false }]);
  });

  it('shows an empty state pointing to the Agents page when there are no agents', async () => {
    mockApi(emptyPipeline(), []);
    renderPage();

    await userEvent.click(await screen.findByRole('button', { name: /cadastrar agente/i }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/agents');
  });

  it('shows one tab at a time, phases first', async () => {
    mockApi();
    renderPage();
    expect(await screen.findByTestId('pipeline-Discovery')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Fases da entrega' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.queryByTestId('pipeline-Doing')).not.toBeInTheDocument();

    await showColumns();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/pipelines/columns');
    expect(screen.getByRole('tab', { name: 'Colunas do Kanban' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('pipeline-Doing')).toBeInTheDocument();
    expect(screen.queryByTestId('pipeline-Discovery')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /salvar pipeline/i })).toBeInTheDocument();
  });

  it('opens the columns tab from its address', async () => {
    mockApi();
    renderPage('/projects/p1/pipelines/columns');
    expect(await screen.findByTestId('pipeline-Doing')).toBeInTheDocument();
  });

  it('falls back to the phases tab for an unknown tab', async () => {
    mockApi();
    renderPage('/projects/p1/pipelines/xyz');
    expect(await screen.findByTestId('pipeline-Discovery')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/pipelines');
  });

  it('keeps unsaved edits across tabs and saves both at once', async () => {
    const save = mockApi();
    renderPage();

    const discovery = await screen.findByTestId('pipeline-Discovery');
    await userEvent.click(within(discovery).getByRole('button', { name: /passo/i }));
    await showColumns();
    const doing = await screen.findByTestId('pipeline-Doing');
    await userEvent.click(within(doing).getByRole('button', { name: /passo/i }));
    await userEvent.click(screen.getByRole('tab', { name: 'Fases da entrega' }));
    expect(within(await screen.findByTestId('pipeline-Discovery')).getByLabelText('Agente do passo 1')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    const body = save.mock.calls[0]![1];
    expect(body.phases?.discovery).toEqual([{ agent_id: 'dev', chain_previous: false }]);
    expect(body.columns?.doing?.steps).toEqual([{ agent_id: 'dev', chain_previous: false }]);
  });

  describe('Discover tab', () => {
    const discoverAgent = makeAgent({ id: 'disc', name: 'Discover' });
    const scripted = makeAgent({ id: 'cmd', name: 'Scripted', command: 'make docs' });
    const showDiscover = () => userEvent.click(screen.getByRole('tab', { name: 'Discover' }));

    it('lists only read-only agents without a command, plus "Nenhum"', async () => {
      mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent, scripted]);
      renderPage();
      await screen.findByTestId('pipeline-Discovery');
      await showDiscover();
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/pipelines/discover');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Reviewer', 'Discover']);
      expect(select).toHaveValue('');
    });

    it('saves the chosen agent in discover', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent]);
      renderPage('/projects/p1/pipelines/discover');
      await userEvent.selectOptions(await screen.findByLabelText('Agente de Discover'), 'disc');
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1].discover).toEqual([{ agent_id: 'disc' }]);
    });

    it('unlinks with "Nenhum"', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [{ agent_id: 'disc', chain_previous: false }] }, [dev, discoverAgent]);
      renderPage('/projects/p1/pipelines/discover');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(select).toHaveValue('disc');
      await userEvent.selectOptions(select, '');
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1].discover).toEqual([]);
    });

    it('keeps the link when saving other pipelines', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [{ agent_id: 'disc', chain_previous: false }] }, [dev, discoverAgent]);
      renderPage();
      const discovery = await screen.findByTestId('pipeline-Discovery');
      await userEvent.click(within(discovery).getByRole('button', { name: /passo/i }));
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1].discover).toEqual([{ agent_id: 'disc' }]);
    });
  });
});
