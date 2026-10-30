import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { emptyPipeline, makeIdea, makeProject, renderWithProviders, withProject } from '../test/utils';
import type { IdeaSummary, Pipeline } from '../types/api';
import { DiscoverPage } from './DiscoverPage';

const linked: Pipeline = { ...emptyPipeline(), discover: [{ agent_id: 'disc', chain_previous: false }] };

function summary(overrides: Partial<IdeaSummary> = {}): IdeaSummary {
  const { messages: _m, active_turn: _t, draft: _d, initial_text: _i, closed_at: _c, discarded_at: _x, ...rest } = makeIdea();
  return { ...rest, ...overrides };
}

function renderPage({ items = [] as IdeaSummary[], online = true, pipeline = linked } = {}) {
  vi.spyOn(api, 'listIdeas').mockResolvedValue({ items, next_offset: null });
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  return renderWithProviders(withProject(<DiscoverPage />, makeProject({ runner_online: online })), {
    route: '/projects/p1/discover',
    path: '/projects/:projectId/discover',
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('DiscoverPage', () => {
  it('lists ideas with title, status and relative activity', async () => {
    const recent = new Date(Date.now() - 5 * 60_000).toISOString();
    renderPage({
      items: [
        summary({ id: 'i1', title: 'Exportar PDF', updated_at: recent, has_active_turn: true }),
        summary({ id: 'i2', title: 'Login social', status: 'closed', delivery_id: 'd1' }),
      ],
    });
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(screen.getByText('Em refinamento')).toBeInTheDocument();
    expect(screen.getByText('Fechada')).toBeInTheDocument();
    expect(screen.getByText('há 5 minutos')).toBeInTheDocument();
    expect(screen.getByText('Pensando…')).toBeInTheDocument();
  });

  it('shows an empty state', async () => {
    renderPage();
    expect(await screen.findByTestId('ideas-empty')).toHaveTextContent(/nenhuma ideia ainda/i);
  });

  it('opens the chat when an idea is clicked', async () => {
    renderPage({ items: [summary({ id: 'i7', title: 'Ideia sete' })] });
    await userEvent.click(await screen.findByText('Ideia sete'));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/i7');
  });

  it('creates an idea and opens its chat', async () => {
    const create = vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'new' }));
    renderPage();
    const button = await screen.findByRole('button', { name: /iniciar refinamento/i });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Descreva sua ideia'), '  Exportar relatórios  ');
    await userEvent.click(button);
    expect(create).toHaveBeenCalledWith('p1', 'Exportar relatórios');
    expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/discover/new');
  });

  it('blocks starting while the runner is offline', async () => {
    renderPage({ online: false });
    await userEvent.type(await screen.findByLabelText('Descreva sua ideia'), 'Ideia');
    expect(screen.getByRole('button', { name: /iniciar refinamento/i })).toBeDisabled();
    expect(screen.getByText(/runner offline/i)).toBeInTheDocument();
  });

  it('points to Pipelines when no discover agent is linked', async () => {
    renderPage({ pipeline: { ...emptyPipeline(), discover: [] } });
    const link = await screen.findByRole('link', { name: /pipelines → discover/i });
    expect(link).toHaveAttribute('href', '/projects/p1/settings/pipelines/discover');
    await userEvent.type(screen.getByLabelText('Descreva sua ideia'), 'Ideia');
    expect(screen.getByRole('button', { name: /iniciar refinamento/i })).toBeDisabled();
  });

  it('shows the same notice after a 409 discover_agent_missing', async () => {
    const config = { headers: new AxiosHeaders() };
    vi.spyOn(api, 'createIdea').mockRejectedValue(
      new AxiosError('409', 'ERR_BAD_REQUEST', config, null, {
        status: 409,
        statusText: 'Conflict',
        headers: {},
        config,
        data: { detail: 'Sem agente', code: 'discover_agent_missing' },
      }),
    );
    renderPage({ pipeline: emptyPipeline() });
    await userEvent.type(await screen.findByLabelText('Descreva sua ideia'), 'Ideia');
    await userEvent.click(screen.getByRole('button', { name: /iniciar refinamento/i }));
    expect(await screen.findByText(/nenhum agente de discover configurado/i)).toBeInTheDocument();
  });
});
