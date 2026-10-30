import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { PipelinesPage } from '../../pages/PipelinesPage';
import { emptyPipeline, makeAgent, makePhaseConfig, renderWithProviders, withProject } from '../../test/utils';
import type { Pipeline } from '../../types/api';

const dev = makeAgent({ id: 'dev', name: 'Backend Dev', can_write: true, skills: ['git'] });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

function mockApi(pipeline: Pipeline = emptyPipeline(), agents = [dev, reviewer]) {
  vi.spyOn(api, 'getPhases').mockResolvedValue(makePhaseConfig());
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  vi.spyOn(api, 'listAgents').mockResolvedValue(agents);
  return vi.spyOn(api, 'updatePipeline').mockImplementation(async () => pipeline);
}

// Pipelines is a page of the project properties (feature 026).
function renderPage(route = '/projects/p1/settings/pipelines') {
  return renderWithProviders(withProject(<PipelinesPage />), {
    route,
    path: '/projects/:projectId/settings/pipelines/:tab?',
  });
}

describe('PipelineSettings', () => {
  it('shows an empty state pointing to the Agents page when there are no agents', async () => {
    mockApi(emptyPipeline(), []);
    renderPage();

    await userEvent.click(await screen.findByRole('button', { name: /cadastrar agente/i }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/agents');
  });

  it('has the phases and discover tabs only, phases first', async () => {
    mockApi();
    renderPage();
    expect(await screen.findByTestId('phase-card-discovery')).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Fases da entrega', 'Discover']);
    expect(screen.getByRole('tab', { name: 'Fases da entrega' })).toHaveAttribute('aria-selected', 'true');
    // The phases tab is autosaved.
    expect(screen.queryByRole('button', { name: /salvar pipeline/i })).not.toBeInTheDocument();
  });

  it('points the Execution card to the boards, where its agents now live', async () => {
    mockApi();
    renderPage();
    const execution = await screen.findByTestId('phase-card-execution');
    await userEvent.click(within(execution).getByRole('button', { name: 'Quadros Kanban' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards'));
  });

  it.each(['columns', 'xyz'])('falls back to the phases tab for the %s tab', async (tab) => {
    mockApi();
    renderPage(`/projects/p1/settings/pipelines/${tab}`);
    expect(await screen.findByTestId('phase-card-discovery')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/pipelines');
  });

  describe('Discover tab', () => {
    const discoverAgent = makeAgent({ id: 'disc', name: 'Discover' });
    const scripted = makeAgent({ id: 'cmd', name: 'Scripted', command: 'make docs' });
    const showDiscover = () => userEvent.click(screen.getByRole('tab', { name: 'Discover' }));

    it('lists only read-only agents without a command, plus "Nenhum"', async () => {
      mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent, scripted]);
      renderPage();
      await screen.findByTestId('phase-card-discovery');
      await showDiscover();
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/pipelines/discover');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Reviewer', 'Discover']);
      expect(select).toHaveValue('');
    });

    it('saves the chosen agent in discover, without touching the phases', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent]);
      renderPage('/projects/p1/settings/pipelines/discover');
      await userEvent.selectOptions(await screen.findByLabelText('Agente de Discover'), 'disc');
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1]).toEqual({ discover: [{ agent_id: 'disc' }] });
    });

    it('unlinks with "Nenhum"', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [{ agent_id: 'disc', chain_previous: false }] }, [dev, discoverAgent]);
      renderPage('/projects/p1/settings/pipelines/discover');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(select).toHaveValue('disc');
      await userEvent.selectOptions(select, '');
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1].discover).toEqual([]);
    });
  });
});
