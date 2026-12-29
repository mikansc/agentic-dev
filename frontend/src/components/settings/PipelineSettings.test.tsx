import { QueryClient } from '@tanstack/react-query';
import { act, screen, within } from '@testing-library/react';
import { Profiler } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { PipelinesPage } from '../../pages/PipelinesPage';
import { emptyPipeline, makeAgent, makeAppSettings } from '../../test/factories';
import { renderWithProviders, setupUser, withProject } from '../../test/utils';
import type { Pipeline } from '../../types/api';
import { AGENT_EDIT_UNAVAILABLE } from '../agents/AgentEditLink';
import { PipelineSettings } from './PipelineSettings';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const dev = makeAgent({ id: 'dev', name: 'Backend Dev', can_write: true, skills: ['git'] });
const reviewer = makeAgent({ id: 'rev', name: 'Reviewer' });

// React Query notifies subscribers on a 0ms timer; wait for that turn so the refetch is rendered deterministically.
async function pushPipeline(client: QueryClient, pipeline: Pipeline) {
  await act(async () => {
    client.setQueryData(queryKeys.pipeline('p1'), pipeline);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function mockApi(pipeline: Pipeline = emptyPipeline(), agents = [dev, reviewer]) {
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  vi.spyOn(api, 'listAgents').mockResolvedValue(agents);
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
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

    await user.click(await screen.findByRole('button', { name: /cadastrar agente/i }));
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

  it('does not rehydrate state when a refetched pipeline has a new object with the same content', async () => {
    const pipeline: Pipeline = { ...emptyPipeline(), discover: [{ agent_id: 'rev' }] };
    mockApi(pipeline, [dev, reviewer]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let commits = 0;
    renderWithProviders(
      <Profiler id="pipeline-settings" onRender={() => (commits += 1)}>
        <PipelineSettings projectId="p1" tab="discover" onOpenAgents={() => {}} />
      </Profiler>,
      client,
    );
    expect(await screen.findByLabelText('Agente de Discover')).toHaveValue('rev');
    const before = commits;

    await pushPipeline(client, structuredClone(pipeline));

    expect(screen.getByLabelText('Agente de Discover')).toHaveValue('rev');
    expect(commits - before).toBe(1);
  });

  it('rehydrates state when the saved agents change semantically', async () => {
    const pipeline: Pipeline = { ...emptyPipeline(), discover: [{ agent_id: 'rev' }] };
    mockApi(pipeline, [dev, reviewer]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderWithProviders(
      <PipelineSettings projectId="p1" tab="discover" onOpenAgents={() => {}} />,
      client,
    );
    expect(await screen.findByLabelText('Agente de Discover')).toHaveValue('rev');

    await pushPipeline(client, emptyPipeline());

    expect(screen.getByLabelText('Agente de Discover')).toHaveValue('');
  });

  it('keeps the technical agent read-only and saves every pipeline together', async () => {
    const save = mockApi(emptyPipeline(), [dev, reviewer]);
    renderPage('/projects/p1/settings/pipelines/technical');
    const technical = await screen.findByLabelText('Agente de refinamento técnico');
    expect(within(technical).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Reviewer']);
    await user.selectOptions(technical, 'rev');
    await user.click(screen.getByRole('tab', { name: 'Geração de cards' }));
    // Any agent can generate cards.
    const generation = await screen.findByLabelText('Agente de geração de cards');
    expect(within(generation).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Backend Dev', 'Reviewer']);
    await user.selectOptions(generation, 'dev');
    await user.click(screen.getByRole('button', { name: /salvar pipeline/i }));
    expect(save.mock.calls[0]![1]).toEqual({
      discover: [],
      technical: [{ agent_id: 'rev' }],
      card_generation: [{ agent_id: 'dev' }],
    });
  });

  describe('atalho para editar o agente', () => {
    const ID_A = '11111111-1111-4111-8111-111111111111';
    const ID_B = '22222222-2222-4222-8222-222222222222';
    const agentA = makeAgent({ id: ID_A, name: 'Agente A' });
    const agentB = makeAgent({ id: ID_B, name: 'Agente B' });
    const ghostId = '33333333-3333-4333-8333-333333333333';

    it.each([
      ['discover', 'Agente de Discover'],
      ['technical', 'Agente de refinamento técnico'],
      ['card_generation', 'Agente de geração de cards'],
    ])('aba %s: link real para ?agent=<uuid> ao lado do seletor', async (tab, title) => {
      mockApi({ ...emptyPipeline(), [tab]: [{ agent_id: ID_A }] }, [agentA, agentB]);
      renderPage(`/projects/p1/settings/pipelines/${tab}`);
      await screen.findByLabelText(title);
      expect(screen.getByRole('link', { name: 'Editar agente Agente A' })).toHaveAttribute(
        'href',
        `/projects/p1/settings/agents?agent=${ID_A}`,
      );
    });

    it('atualiza o link ao trocar a seleção', async () => {
      mockApi(emptyPipeline(), [agentA, agentB]);
      renderPage('/projects/p1/settings/pipelines/discover');
      await user.selectOptions(await screen.findByLabelText('Agente de Discover'), ID_B);
      expect(screen.getByRole('link', { name: 'Editar agente Agente B' })).toHaveAttribute(
        'href',
        `/projects/p1/settings/agents?agent=${ID_B}`,
      );
    });

    it('sem seleção: atalho visível e desabilitado com dica', async () => {
      mockApi(emptyPipeline(), [agentA]);
      renderPage('/projects/p1/settings/pipelines/discover');
      await screen.findByLabelText('Agente de Discover');
      expect(screen.queryByRole('link', { name: /editar agente/i })).not.toBeInTheDocument();
      const button = screen.getByRole('button', { name: 'Editar agente' });
      expect(button).toBeDisabled();
      await user.hover(button.parentElement!);
      expect(await screen.findByText(AGENT_EDIT_UNAVAILABLE)).toBeInTheDocument();
    });

    it('agente removido do catálogo: atalho desabilitado', async () => {
      mockApi({ ...emptyPipeline(), discover: [{ agent_id: ghostId }] }, [agentA]);
      renderPage('/projects/p1/settings/pipelines/discover');
      await screen.findByLabelText('Agente de Discover');
      expect(screen.queryByRole('link', { name: /editar agente/i })).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Editar agente' })).toBeDisabled();
    });

    it('estado vazio: sem atalho e Cadastrar agente leva só à listagem', async () => {
      mockApi(emptyPipeline(), []);
      renderPage();
      await user.click(await screen.findByRole('button', { name: /cadastrar agente/i }));
      expect(screen.queryByRole('link', { name: /editar agente/i })).not.toBeInTheDocument();
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/agents');
      expect(screen.getByTestId('location')).not.toHaveTextContent('agent=');
    });
  });

  describe('Discover tab', () => {
    const discoverAgent = makeAgent({ id: 'disc', name: 'Discover' });
    const scripted = makeAgent({ id: 'cmd', name: 'Scripted', command: 'make docs' });
    const showDiscover = () => user.click(screen.getByRole('tab', { name: 'Discover' }));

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
      await user.selectOptions(await screen.findByLabelText('Agente de Discover'), 'disc');
      await user.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1]).toMatchObject({ discover: [{ agent_id: 'disc' }] });
    });

    it('unlinks with "Nenhum"', async () => {
      const save = mockApi({ ...emptyPipeline(), discover: [{ agent_id: 'disc' }] }, [dev, discoverAgent]);
      renderPage('/projects/p1/settings/pipelines/discover');
      const select = await screen.findByLabelText('Agente de Discover');
      expect(select).toHaveValue('disc');
      await user.selectOptions(select, '');
      await user.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1].discover).toEqual([]);
    });
  });

  describe('Global agents', () => {
    const localRev = makeAgent({ id: 'local-rev', name: 'Reviewer', is_global: false });
    const globalRev = makeAgent({ id: 'global-rev', name: 'Reviewer', is_global: true, project_id: null });
    const globalWriter = makeAgent({
      id: 'global-writer',
      name: 'Global Coder',
      is_global: true,
      project_id: null,
      can_write: true,
      skills: ['git'],
    });
    const globalCmd = makeAgent({
      id: 'global-cmd',
      name: 'Global Script',
      is_global: true,
      project_id: null,
      command: 'make check',
    });

    it('disambiguates local and global homonyms, keeps compatibility filters, and saves global agents', async () => {
      const save = mockApi(emptyPipeline(), [localRev, globalRev, globalWriter, globalCmd]);
      renderPage('/projects/p1/settings/pipelines/discover');

      const discoverSelect = await screen.findByLabelText('Agente de Discover');
      expect(within(discoverSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Nenhum',
        'Reviewer',
        'Reviewer (Global)',
      ]);

      await user.selectOptions(discoverSelect, 'local-rev');
      expect(screen.queryByText('Global')).not.toBeInTheDocument();

      await user.selectOptions(discoverSelect, 'global-rev');
      expect(screen.getByText('Global')).toBeInTheDocument();

      await user.click(screen.getByRole('tab', { name: 'Refinamento técnico' }));
      const technicalSelect = await screen.findByLabelText('Agente de refinamento técnico');
      expect(within(technicalSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Nenhum',
        'Reviewer',
        'Reviewer (Global)',
      ]);
      await user.selectOptions(technicalSelect, 'global-rev');

      await user.click(screen.getByRole('tab', { name: 'Geração de cards' }));
      const generationSelect = await screen.findByLabelText('Agente de geração de cards');
      expect(within(generationSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Nenhum',
        'Reviewer',
        'Reviewer (Global)',
        'Global Coder (Global)',
        'Global Script (Global)',
      ]);
      await user.selectOptions(generationSelect, 'global-writer');
      expect(screen.getByText('Global')).toBeInTheDocument();
      expect(screen.getByText('pode gravar')).toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /salvar pipeline/i }));
      expect(save.mock.calls[0]![1]).toEqual({
        discover: [{ agent_id: 'global-rev' }],
        technical: [{ agent_id: 'global-rev' }],
        card_generation: [{ agent_id: 'global-writer' }],
      });
    });

    it('formats an incompatible linked global agent with (Global) and (incompatível)', async () => {
      mockApi({ ...emptyPipeline(), discover: [{ agent_id: 'global-writer' }] }, [
        localRev,
        globalWriter,
      ]);
      renderPage('/projects/p1/settings/pipelines/discover');

      const discoverSelect = await screen.findByLabelText('Agente de Discover');
      expect(within(discoverSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'Nenhum',
        'Reviewer',
        'Global Coder (Global) (incompatível)',
      ]);
      expect(screen.getByText('Global')).toBeInTheDocument();
      expect(screen.getByText('pode gravar')).toBeInTheDocument();
    });
  });
});
