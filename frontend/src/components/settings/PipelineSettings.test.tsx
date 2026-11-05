import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { PipelinesPage } from '../../pages/PipelinesPage';
import { emptyPipeline, makeAgent, renderWithProviders, withProject } from '../../test/utils';
import type { Pipeline } from '../../types/api';

const dev = makeAgent({ id: 'dev', name: 'Backend Dev', can_write: true, skills: ['git'] });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

function mockApi(pipeline: Pipeline = emptyPipeline(), agents = [dev, reviewer]) {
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
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/agents');
  });

  it('has the Discover, technical and card generation tabs, Discover first', async () => {
    mockApi();
    renderPage();
    expect(await screen.findByLabelText('Agente de Discover')).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual([
      'Discover',
      'Refinamento técnico',
      'Geração de cards',
    ]);
    expect(screen.getByRole('tab', { name: 'Discover' })).toHaveAttribute('aria-selected', 'true');
  });

  it.each(['phases', 'xyz'])('falls back to the Discover tab for the %s tab', async (tab) => {
    mockApi();
    renderPage(`/projects/p1/settings/pipelines/${tab}`);
    expect(await screen.findByLabelText('Agente de Discover')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/pipelines');
  });

  it('keeps the technical agent read-only and saves every pipeline together', async () => {
    const save = mockApi(emptyPipeline(), [dev, reviewer]);
    renderPage('/projects/p1/settings/pipelines/technical');
    const technical = await screen.findByLabelText('Agente de refinamento técnico');
    expect(within(technical).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Reviewer']);
    await userEvent.selectOptions(technical, 'rev');
    await userEvent.click(screen.getByRole('tab', { name: 'Geração de cards' }));
    // Any agent can generate cards.
    const generation = await screen.findByLabelText('Agente de geração de cards');
    expect(within(generation).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Backend Dev', 'Reviewer']);
    await userEvent.selectOptions(generation, 'dev');
    await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save.mock.calls[0]![1]).toEqual({
      discover: [],
      technical: [{ agent_id: 'rev' }],
      card_generation: [{ agent_id: 'dev' }],
    });
  });

  describe('Discover tab', () => {
    const discoverAgent = makeAgent({ id: 'disc', name: 'Discover' });
    const scripted = makeAgent({ id: 'cmd', name: 'Scripted', command: 'make docs' });
    const showDiscover = () => userEvent.click(screen.getByRole('tab', { name: 'Discover' }));

    it('lists only read-only agents without a command, plus "Nenhum"', async () => {
      mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent, scripted]);
      renderPage('/projects/p1/settings/pipelines/technical');
      await screen.findByLabelText('Agente de refinamento técnico');
      await showDiscover();
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/pipelines');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Reviewer', 'Discover']);
      expect(select).toHaveValue('');
    });

    it('saves the chosen agent in discover', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [] }, [dev, reviewer, discoverAgent]);
      renderPage('/projects/p1/settings/pipelines/discover');
      await userEvent.selectOptions(await screen.findByLabelText('Agente de Discover'), 'disc');
      await userEvent.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1]).toMatchObject({ discover: [{ agent_id: 'disc' }] });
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
