import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeIdea, makeProject, renderWithProviders, withProject } from '../test/utils';
import type { Idea } from '../types/api';
import { IdeaReviewPage } from './IdeaReviewPage';

const draft = {
  title: 'Exportar relatórios',
  objective: 'Permitir exportar em PDF',
  prd: '# PRD\n\n## Problema\n\nSem exportação.',
  drafted_at: '2026-10-28T11:00:00Z',
};

function renderPage(idea: Idea) {
  vi.spyOn(api, 'getIdea').mockResolvedValue(idea);
  return renderWithProviders(withProject(<IdeaReviewPage />, makeProject()), {
    route: `/projects/p1/discover/${idea.id}/review`,
    path: '/projects/:projectId/discover/:ideaId/review',
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('IdeaReviewPage', () => {
  it('prefills the fields from the draft', async () => {
    renderPage(makeIdea({ draft }));
    expect(await screen.findByLabelText('Título')).toHaveValue(draft.title);
    expect(screen.getByLabelText('Objetivo')).toHaveValue(draft.objective);
    expect(screen.getByLabelText('PRD')).toHaveValue(draft.prd);
  });

  it('switches between editing and previewing the PRD', async () => {
    renderPage(makeIdea({ draft }));
    await userEvent.click(await screen.findByRole('tab', { name: 'Visualizar' }));
    expect(screen.getByRole('heading', { name: 'Problema' })).toBeInTheDocument();
    expect(screen.queryByLabelText('PRD')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Editar' }));
    expect(screen.getByLabelText('PRD')).toHaveValue(draft.prd);
  });

  it('navigates between the PRD tabs with the arrow keys', async () => {
    renderPage(makeIdea({ draft }));
    const edit = await screen.findByRole('tab', { name: 'Editar' });
    edit.focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Visualizar' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Visualizar' })).toHaveFocus();
  });

  it('shows the objective in the interface font', async () => {
    renderPage(makeIdea({ draft }));
    expect(getComputedStyle(await screen.findByLabelText('Objetivo')).fontFamily).toContain('Inter');
  });

  it('goes back to the chat without calling the API', async () => {
    const confirm = vi.spyOn(api, 'confirmIdea');
    renderPage(makeIdea({ draft }));
    await userEvent.click(await screen.findByRole('button', { name: /voltar ao chat/i }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/i1');
    expect(confirm).not.toHaveBeenCalled();
  });

  it('creates the epic with the edited values and opens it', async () => {
    const confirm = vi
      .spyOn(api, 'confirmIdea')
      .mockResolvedValue({ idea: makeIdea({ status: 'closed', epic_id: 'd9', draft }), epic_id: 'd9' });
    renderPage(makeIdea({ draft }));
    const title = await screen.findByLabelText('Título');
    await userEvent.clear(title);
    await userEvent.type(title, 'Exportar PDF');
    await userEvent.type(screen.getByLabelText('PRD'), '\nLinha nova');
    await userEvent.click(screen.getByRole('button', { name: /criar épico/i }));
    expect(confirm).toHaveBeenCalledWith('i1', {
      title: 'Exportar PDF',
      objective: draft.objective,
      prd: `${draft.prd}\nLinha nova`,
    });
    expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/epics/d9');
  });

  it('blocks creating without a title', async () => {
    renderPage(makeIdea({ draft }));
    await userEvent.clear(await screen.findByLabelText('Título'));
    expect(screen.getByRole('button', { name: /criar épico/i })).toBeDisabled();
  });

  it('redirects to the chat when there is no draft', async () => {
    renderPage(makeIdea({ draft: null }));
    await vi.waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/projects\/p1\/discover\/i1$/));
  });
});
