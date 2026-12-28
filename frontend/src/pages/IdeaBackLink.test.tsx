import { screen, waitFor } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { Route, Routes } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { emptyPipeline, makeAppSettings, makeEpic, makeIdea, makeProject } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { IdeaSummary } from '../types/api';
import { DiscoverPage } from './DiscoverPage';
import { IdeaChatPage } from './IdeaChatPage';
import { IdeaReviewPage } from './IdeaReviewPage';

let user: ReturnType<typeof setupUser>;

const VIEW = '?status=closed&q=pdf';
const draft = { title: 'T', objective: 'O', prd: '# PRD', drafted_at: '2026-10-28T11:00:00Z' };

function summary(overrides: Partial<IdeaSummary> = {}): IdeaSummary {
  const { messages: _m, active_turn: _t, draft: _d, initial_text: _i, closed_at: _c, discarded_at: _x, ...rest } = makeIdea();
  return { ...rest, ...overrides };
}

function renderApp(route: string | { pathname: string; state?: unknown }, idea: ReturnType<typeof makeIdea> | Error = makeIdea({ id: 'i1', status: 'refining', draft })) {
  vi.spyOn(api, 'listIdeas').mockResolvedValue({
    items: [summary({ id: 'i1', title: 'Exportar PDF' })],
    next_offset: null,
    total: 1,
    project_total: 1,
  });
  if (idea instanceof Error) vi.spyOn(api, 'getIdea').mockRejectedValue(idea);
  else vi.spyOn(api, 'getIdea').mockResolvedValue(idea);
  vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'd7' }));
  vi.spyOn(api, 'getPipeline').mockResolvedValue({
    ...emptyPipeline(),
    discover: [{ agent_id: 'disc', chain_previous: false }],
  });
  const project = makeProject();
  return renderWithProviders(
    <Routes>
      <Route path="/projects/:projectId/discover" element={withProject(<DiscoverPage />, project)} />
      <Route path="/projects/:projectId/discover/:ideaId" element={withProject(<IdeaChatPage />, project)} />
      <Route path="/projects/:projectId/discover/:ideaId/review" element={withProject(<IdeaReviewPage />, project)} />
    </Routes>,
    { route },
  );
}

const location = () => screen.getByTestId('location');
const backLink = () => screen.findByRole('link', { name: /Ideias/ });

beforeEach(() => {
  user = setupUser();
  vi.restoreAllMocks();
  vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'listGitHubLabels').mockResolvedValue({ items: [], truncated: false });
  vi.spyOn(api, 'listBoards').mockResolvedValue([]);
  vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([]);
});

describe('back link of the idea', () => {
  it('returns to the filtered view the idea was opened from', async () => {
    renderApp(`/projects/p1/discover${VIEW}`);
    await user.click(await screen.findByText('Exportar PDF'));
    await user.click(await backLink());
    await waitFor(() => expect(location()).toHaveTextContent('/projects/p1/discover'));
    expect(location()).toHaveAttribute('data-search', VIEW);
  });

  it('keeps the view across the review and back to the chat', async () => {
    renderApp(`/projects/p1/discover${VIEW}`);
    await user.click(await screen.findByText('Exportar PDF'));
    await user.click(await screen.findByRole('link', { name: /Revisar PRD/ }));
    await user.click(await screen.findByRole('button', { name: /Voltar ao chat/ }));
    await user.click(await backLink());
    await waitFor(() => expect(location()).toHaveAttribute('data-search', VIEW));
  });

  it('keeps the view of the link after registering an idea', async () => {
    vi.spyOn(api, 'createIdea').mockResolvedValue(makeIdea({ id: 'i1', status: 'awaiting' }));
    renderApp(`/projects/p1/discover${VIEW}`);
    await user.type(await screen.findByLabelText('Descreva sua ideia'), 'Nova');
    await user.click(screen.getByRole('button', { name: 'Registrar ideia' }));
    await user.click(await backLink());
    await waitFor(() => expect(location()).toHaveAttribute('data-search', VIEW));
  });

  it('goes back to all the ideas when the idea was opened by another path', async () => {
    renderApp('/projects/p1/discover/i1');
    await user.click(await backLink());
    await waitFor(() => expect(location()).toHaveTextContent('/projects/p1/discover'));
    expect(location()).toHaveAttribute('data-search', '');
  });

  it('ignores an invalid history state without failing', async () => {
    renderApp({ pathname: '/projects/p1/discover/i1', state: { discoverSearch: 42 } });
    await user.click(await backLink());
    await waitFor(() => expect(location()).toHaveTextContent('/projects/p1/discover'));
    expect(location()).toHaveAttribute('data-search', '');
  });

  it('keeps the view on the way back from an idea that was not found', async () => {
    const notFound = new AxiosError('not found', '404', undefined, null, { status: 404 } as AxiosResponse);
    renderApp({ pathname: '/projects/p1/discover/missing', state: { discoverSearch: VIEW } }, notFound);
    await user.click(await screen.findByRole('link', { name: 'Voltar às ideias' }));
    await waitFor(() => expect(location()).toHaveTextContent('/projects/p1/discover'));
    expect(location()).toHaveAttribute('data-search', VIEW);
  });
});
