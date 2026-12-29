import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeAppSettings, makeBoard, makeIdea, makeProject } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { Idea } from '../types/api';
import { IdeaReviewPage } from './IdeaReviewPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  // Without boards the creation sends no board_id; the tests that pick a board mock their own list.
  vi.spyOn(api, 'listBoards').mockResolvedValue([]);
});

describe('IdeaReviewPage', () => {
  it('exposes the review form with an accessible name', async () => {
    renderPage(makeIdea({ draft }));
    expect(await screen.findByRole('form', { name: 'Revisão do PRD' })).toBeInTheDocument();
  });

  it('gives the PRD preview a 320px minimum height', async () => {
    renderPage(makeIdea({ draft }));
    await user.click(await screen.findByRole('tab', { name: 'Visualizar' }));
    expect(getComputedStyle(screen.getByTestId('prd-preview')).minHeight).toBe('320px');
  });

  it('announces the idea loading state as a status', () => {
    vi.spyOn(api, 'getIdea').mockReturnValue(new Promise<Idea>(() => {}));
    renderWithProviders(withProject(<IdeaReviewPage />, makeProject()), {
      route: '/projects/p1/discover/i1/review',
      path: '/projects/:projectId/discover/:ideaId/review',
    });
    expect(screen.getByText('Carregando ideia…')).toHaveAttribute('role', 'status');
  });

  it('prefills the fields from the draft', async () => {
    renderPage(makeIdea({ draft }));
    expect(await screen.findByLabelText('Título')).toHaveValue(draft.title);
    expect(screen.getByLabelText('Objetivo')).toHaveValue(draft.objective);
    expect(screen.getByLabelText('PRD')).toHaveValue(draft.prd);
  });

  it('switches between editing and previewing the PRD', async () => {
    renderPage(makeIdea({ draft }));
    await user.click(await screen.findByRole('tab', { name: 'Visualizar' }));
    expect(screen.getByRole('heading', { name: 'Problema' })).toBeInTheDocument();
    expect(screen.queryByLabelText('PRD')).not.toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Editar' }));
    expect(screen.getByLabelText('PRD')).toHaveValue(draft.prd);
  });

  it('navigates between the PRD tabs with the arrow keys', async () => {
    renderPage(makeIdea({ draft }));
    const edit = await screen.findByRole('tab', { name: 'Editar' });
    edit.focus();
    await user.keyboard('{ArrowRight}');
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
    await user.click(await screen.findByRole('button', { name: /voltar ao chat/i }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/discover/i1');
    expect(confirm).not.toHaveBeenCalled();
  });

  it('creates the epic with the edited values and opens it', async () => {
    const confirm = vi
      .spyOn(api, 'confirmIdea')
      .mockResolvedValue({ idea: makeIdea({ status: 'closed', epic_id: 'd9', draft }), epic_id: 'd9' });
    renderPage(makeIdea({ draft }));
    const title = await screen.findByLabelText('Título');
    await user.clear(title);
    await user.type(title, 'Exportar PDF');
    await user.type(screen.getByLabelText('PRD'), '\nLinha nova');
    await user.click(screen.getByRole('button', { name: /criar épico/i }));
    expect(confirm).toHaveBeenCalledWith('i1', {
      title: 'Exportar PDF',
      objective: draft.objective,
      prd: `${draft.prd}\nLinha nova`,
    });
    await vi.waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/epics/d9'));
  });

  it('blocks creating without a title', async () => {
    renderPage(makeIdea({ draft }));
    await user.clear(await screen.findByLabelText('Título'));
    expect(screen.getByRole('button', { name: /criar épico/i })).toBeDisabled();
  });

  it('redirects to the chat when there is no draft', async () => {
    renderPage(makeIdea({ draft: null }));
    await vi.waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/projects\/p1\/discover\/i1$/));
  });

  it('preselects the default board and sends board_id when creating a new epic from PRD', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    const confirm = vi
      .spyOn(api, 'confirmIdea')
      .mockResolvedValue({ idea: makeIdea({ status: 'closed', epic_id: 'd9', draft }), epic_id: 'd9' });
    renderPage(makeIdea({ draft, epic_id: null }));

    const select = await screen.findByLabelText('Quadro dos cards');
    await vi.waitFor(() => expect(select).toHaveValue('b1'));
    await user.selectOptions(select, 'b2');
    await user.click(screen.getByRole('button', { name: /criar épico/i }));

    expect(confirm).toHaveBeenCalledWith('i1', {
      title: draft.title,
      objective: draft.objective,
      prd: draft.prd,
      board_id: 'b2',
    });
  });

  it('hides the board selector and omits board_id when reconfirming an existing epic PRD', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    const confirm = vi
      .spyOn(api, 'confirmIdea')
      .mockResolvedValue({ idea: makeIdea({ status: 'closed', epic_id: 'e1', draft }), epic_id: 'e1' });
    renderPage(makeIdea({ draft, epic_id: 'e1' }));

    await screen.findByLabelText('Título');
    expect(screen.queryByLabelText('Quadro dos cards')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /criar épico/i }));

    expect(confirm).toHaveBeenCalledWith('i1', {
      title: draft.title,
      objective: draft.objective,
      prd: draft.prd,
    });
  });
});
