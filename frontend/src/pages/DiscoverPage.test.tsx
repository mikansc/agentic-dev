import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { emptyPipeline, makeIdea, makeProject, renderWithProviders, withProject } from '../test/utils';
import type { GitHubIssue, IdeaSummary, Pipeline } from '../types/api';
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

const HEADING = 'Exportar PDF\nhttps://github.com/acme/demo/issues/7';

function gitHubIssue(overrides: Partial<GitHubIssue> = {}): GitHubIssue {
  return {
    number: 7,
    title: 'Exportar PDF',
    html_url: 'https://github.com/acme/demo/issues/7',
    labels: [],
    created_at: '2026-10-28T12:00:00Z',
    comments: 0,
    body: 'Corpo da issue',
    ...overrides,
  };
}

/** Goes through the modal and imports the issue, as the user does. */
async function importIssue(issue: GitHubIssue = gitHubIssue()) {
  const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue({ items: [issue], next_page: null, truncated: false });
  await userEvent.click(await screen.findByRole('button', { name: 'Importar ideias' }));
  await userEvent.click(screen.getByRole('button', { name: 'Abrir Issues do repositório' }));
  await userEvent.click(await screen.findByRole('button', { name: `Importar issue #${issue.number}` }));
  return list;
}

const composer = () => screen.getByLabelText('Descreva sua ideia');
const start = () => screen.getByRole('button', { name: /iniciar refinamento/i });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'listGitHubLabels').mockResolvedValue({ items: [], truncated: false });
});

describe('DiscoverPage', () => {
  it('lists ideas with title, status and relative activity', async () => {
    const recent = new Date(Date.now() - 5 * 60_000).toISOString();
    renderPage({
      items: [
        summary({ id: 'i1', title: 'Exportar PDF', updated_at: recent, has_active_turn: true }),
        summary({ id: 'i2', title: 'Login social', status: 'closed', epic_id: 'd1' }),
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
    expect(link).toHaveAttribute('href', '/projects/p1/settings/pipelines');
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

  it('opens Importar ideias with the issues source and its call to action', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Importar ideias' }));
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(screen.getByText('Issues do repositório')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Abrir Issues do repositório' })).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it('keeps Importar ideias available with the runner offline and no discover agent', async () => {
    renderPage({ online: false, pipeline: { ...emptyPipeline(), discover: [] } });
    await screen.findByRole('link', { name: /pipelines → discover/i });
    const button = screen.getByRole('button', { name: 'Importar ideias' });
    expect(button).toBeEnabled();
    await userEvent.click(button);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
  });

  it('replaces the typed text with the issue and closes the modal, without confirmation or a new call', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderPage();
    await userEvent.type(await screen.findByLabelText('Descreva sua ideia'), 'Texto já digitado');
    const list = await importIssue();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(composer()).toHaveValue(`${HEADING}\n\nCorpo da issue`);
    expect(list).toHaveBeenCalledTimes(1);
    expect(create).not.toHaveBeenCalled();
  });

  it('keeps the modal open and starts nothing on Enter in the search field', async () => {
    const create = vi.spyOn(api, 'createIdea');
    vi.spyOn(api, 'listGitHubIssues').mockResolvedValue({ items: [gitHubIssue()], next_page: null, truncated: false });
    renderPage();
    await userEvent.type(await screen.findByLabelText('Descreva sua ideia'), 'Rascunho');
    await userEvent.click(await screen.findByRole('button', { name: 'Importar ideias' }));
    await userEvent.click(screen.getByRole('button', { name: 'Abrir Issues do repositório' }));
    await userEvent.type(await screen.findByRole('searchbox'), 'pdf{Enter}');
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(screen.getByRole('searchbox')).toHaveValue('pdf');
    expect(create).not.toHaveBeenCalled();
  });

  it('starts the refinement with the imported text after it is edited', async () => {
    const create = vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'new' }));
    renderPage();
    await importIssue();
    await userEvent.type(composer(), ' revisado');
    await userEvent.click(start());
    expect(create).toHaveBeenCalledWith('p1', `${HEADING}\n\nCorpo da issue revisado`);
    expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/discover/new');
  });

  it.each([
    ['no body', null],
    ['a blank body', ' \n\t '],
  ])('fills only the title and the link for an issue with %s', async (_name, body) => {
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(HEADING);
    expect(start()).toBeEnabled();
  });

  it('takes a text over the limit whole and blocks starting until it is reduced', async () => {
    const body = 'x'.repeat(20_001);
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(`${HEADING}\n\n${body}`);
    expect(screen.getByText(/o texto passa de/i)).toBeInTheDocument();
    expect(start()).toBeDisabled();
    await userEvent.clear(composer());
    await userEvent.type(composer(), 'Ideia reduzida');
    expect(screen.queryByText(/o texto passa de/i)).not.toBeInTheDocument();
    expect(start()).toBeEnabled();
  });

  it('imports with the runner offline, and starting stays blocked with the notice', async () => {
    renderPage({ online: false });
    await importIssue();
    expect(composer()).toHaveValue(`${HEADING}\n\nCorpo da issue`);
    expect(start()).toBeDisabled();
    expect(screen.getByText(/runner offline: conecte um runner/i)).toBeInTheDocument();
  });

  it('keeps the body as plain text in the composer', async () => {
    const body = '<img src="x" alt="corpo"> **negrito**';
    renderPage();
    await importIssue(gitHubIssue({ body }));
    expect(composer()).toHaveValue(`${HEADING}\n\n${body}`);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});
