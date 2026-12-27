import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import { useNavigate } from 'react-router';
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import {
  CLONE_MISSING_LINK,
  CLONE_RESCAN_LABEL,
  CLONE_MISSING_TEXT,
  CLONE_REVIEW_LABEL,
  RUNNER_OFFLINE_LINK,
  RUNNER_OFFLINE_TEXT,
} from '../components/kanban/RunnerOfflineBanner';
import { applyServerEvent, queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { makeAppSettings, makeBoard, makeBoardColumns, makeCard, makeEpic, makeEpicSummary, makeMe, makeProject, makeProjectRepository, makeRunner } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { Board, TaskCard } from '../types/api';
import { ProjectContext } from '../components/layout/ProjectContext';
import { lastBoardKey } from '../services/preferences';
import { BOARD_NOT_FOUND, BoardPage } from './BoardPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
  vi.spyOn(api, 'getPendingClone').mockResolvedValue(null);
});

const main = makeBoard();
const spec = makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false, description: 'Fluxo speckit' });
const auth = makeEpicSummary({
  id: 'e1',
  title: 'Autenticação via GitHub',
  cards_total: 2,
  updated_at: '2026-10-20T10:00:00Z',
});
const billing = makeEpicSummary({
  id: 'e2',
  title: 'Cobrança recorrente',
  cards_total: 1,
  updated_at: '2026-10-10T10:00:00Z',
});

const render = (route = '/projects/p1/board') =>
  renderWithProviders(withProject(<BoardPage />), { route, path: '/projects/:projectId/board' });
const location = () => screen.getByTestId('location');

function BackButton() {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => void navigate(-1)}>
      Voltar
    </button>
  );
}

function KanbanLink() {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => void navigate('/projects/p1/board')}>
      Ir ao Kanban
    </button>
  );
}

const renderWithKanbanLink = (route = '/projects/p1/board') =>
  renderWithProviders(withProject(<><BoardPage /><KanbanLink /></>), {
    route,
    path: '/projects/:projectId/board',
  });

const renderWithBack = (route = '/projects/p1/board') =>
  renderWithProviders(withProject(<><BoardPage /><BackButton /></>), {
    route,
    path: '/projects/:projectId/board',
  });

// The board shown comes from ?board=PREFIX (feature 026, R13).
describe('BoardPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([main, spec]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ id: 'u1' }));
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    vi.spyOn(api, 'getBoard').mockImplementation(async (_p, boardId) =>
      boardId === 'b2'
        ? [makeCard({ id: 's1', board_id: 'b2', key: 'SPEC-1', title: 'Escrever spec', epic_id: null })]
        : [makeCard({ id: 'm1', title: 'Setup auth' })],
    );
  });

  it('announces the board loading as a status until the list arrives', async () => {
    let resolveBoards: (boards: Board[]) => void = () => {};
    vi.spyOn(api, 'listBoards').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveBoards = resolve;
        }),
    );

    render();
    expect(screen.getByText('Carregando quadros…')).toHaveAttribute('role', 'status');

    await act(async () => resolveBoards([main]));
    expect(await screen.findByRole('button', { name: 'Quadro' })).toBeInTheDocument();
  });

  it('shows the default board without a query, and offers a new card even when empty', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    render();
    const selector = await screen.findByRole('button', { name: 'Quadro' });
    await user.click(selector);
    const list = screen.getByRole('listbox', { name: 'Quadro' });
    expect(within(list).getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(within(list).getByText('padrão')).toBeInTheDocument();
    expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', undefined);
    await user.click(screen.getByRole('button', { name: /novo card/i }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
  });

  it('shows the board of ?board= (any case) with its cards and keys', async () => {
    render('/projects/p1/board?board=spec');
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    expect(screen.getByText('SPEC-1')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Quadro' })).toHaveTextContent('Speckit');
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('keeps the origin board working without a card in the query', async () => {
    const openCard = vi.fn();
    renderWithProviders(withProject(<BoardPage />, makeProject(), openCard), {
      route: '/projects/p1/board?board=SPEC',
      path: '/projects/:projectId/board',
    });

    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b2', undefined));
    expect(openCard).not.toHaveBeenCalled();
  });

  it('falls back to the default board for an unknown prefix, dropping the query and saying so', async () => {
    render('/projects/p1/board?board=XYZ');
    expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
    expect(screen.getByText(BOARD_NOT_FOUND).closest('[role="status"]')).toHaveTextContent(BOARD_NOT_FOUND);
    expect(await screen.findByText('Setup auth')).toBeInTheDocument();
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
    await user.click(screen.getByRole('button', { name: 'Fechar aviso' }));
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('keeps the epic and card params when falling back from an unknown board', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: 'Auth' }));
    render('/projects/p1/board?board=XYZ&epic=e1&card=SPEC-1');
    expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1&card=SPEC-1'));
    expect(screen.getByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
  });

  it('switches boards with a history entry; the default board drops the query', async () => {
    render();
    await user.click(await screen.findByRole('button', { name: 'Quadro' }));
    await user.click(await screen.findByRole('option', { name: /Speckit/ }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    await user.click(await screen.findByRole('option', { name: /Kanban/ }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
  });

  describe('last board viewed (feature 446bafea)', () => {
    it('saves the board of ?board= and restores it, replacing the URL, when the Kanban opens without a query', async () => {
      const first = render('/projects/p1/board?board=SPEC');
      expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2'));
      first.unmount();

      render('/projects/p1/board');
      expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
      expect(await screen.findByRole('button', { name: 'Quadro' })).toHaveTextContent('Speckit');
    });

    it('restores the saved board without showing, fetching or clearing the default board first', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'b2');
      const removeItem = vi.spyOn(Storage.prototype, 'removeItem');
      onTestFinished(() => removeItem.mockRestore());
      render('/projects/p1/board');
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
      expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
      expect(vi.mocked(api.getBoard).mock.calls.map(([, boardId]) => boardId)).not.toContain('b1');
      expect(removeItem).not.toHaveBeenCalledWith('agentic:v1:alice:last-board:p1');
      expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2');
    });

    it('restores the saved board on a new navigation to the Kanban without ?board= while the page is open', async () => {
      renderWithKanbanLink('/projects/p1/board?board=SPEC');
      expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2'));
      await user.click(screen.getByRole('button', { name: 'Ir ao Kanban' }));
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
      expect(await screen.findByRole('button', { name: 'Quadro' })).toHaveTextContent('Speckit');
      expect(screen.getByText('Escrever spec')).toBeInTheDocument();
      expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2');
    });

    it('does not restore the board saved by another user of the same browser', async () => {
      const first = render('/projects/p1/board?board=SPEC');
      expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2'));
      first.unmount();

      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ id: 'u2', username: 'bob' }));
      render('/projects/p1/board');
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      expect(location()).toHaveAttribute('data-search', '');
      expect(screen.getByRole('button', { name: 'Quadro' })).toHaveTextContent('Kanban');
      expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2');
    });

    it('restores the saved board keeping the epic and card params', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'b2');
      vi.spyOn(api, 'listEpics').mockResolvedValue([auth]);
      vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: auth.title }));
      render('/projects/p1/board?epic=e1&card=SPEC-1');
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1&card=SPEC-1&board=SPEC'));
      expect(await screen.findByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
    });

    it('prefers a valid ?board= over the saved board, saving what is shown', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'b2');
      render('/projects/p1/board?board=DE');
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      expect(location()).toHaveAttribute('data-search', '?board=DE');
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBeNull());
    });

    it('clears the saved board when the default board is chosen, and does not restore it again', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'b2');
      render();
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
      await user.click(await screen.findByRole('button', { name: 'Quadro' }));
      await user.click(await screen.findByRole('option', { name: /Kanban/ }));
      await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBeNull();
    });

    it('saves the board chosen in the selector', async () => {
      render();
      await user.click(await screen.findByRole('button', { name: 'Quadro' }));
      await user.click(await screen.findByRole('option', { name: /Speckit/ }));
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2'));
    });

    it('drops a saved board that no longer exists and shows the default', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'gone');
      render();
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      expect(location()).toHaveAttribute('data-search', '');
      await waitFor(() => expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBeNull());
    });

    it('keeps the unknown-prefix warning, shows the default and clears the saved board', async () => {
      localStorage.setItem(lastBoardKey('alice', 'p1'), 'b2');
      render('/projects/p1/board?board=XYZ');
      expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
      expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBeNull();
    });

    it('does not restore the saved board when going back inside the same Kanban visit', async () => {
      renderWithBack();
      await user.click(await screen.findByRole('button', { name: 'Quadro' }));
      await user.click(await screen.findByRole('option', { name: /Speckit/ }));
      await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
      await user.click(screen.getByRole('button', { name: 'Voltar' }));
      await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
      expect(await screen.findByText('Setup auth')).toBeInTheDocument();
      expect(location()).toHaveAttribute('data-search', '');
    });
  });

  it('creates new cards on the board shown, offering the epic on any board (feature 029)', async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ board_id: 'b2' }));
    render('/projects/p1/board?board=SPEC');
    await user.click(await screen.findByRole('button', { name: /novo card/i }));
    expect(screen.getByRole('combobox', { name: 'Épico' })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/título/i), 'Nova spec');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Nova spec',
      description: '',
      type: 'task',
      epic_id: null,
      board_id: 'b2',
      github_issue_number: null,
      repository_id: 'repo-1',
    });
  });

  it('filters by epic from ?epic= and removes the filter from its chip (feature 029)', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: 'Auth' }));
    render('/projects/p1/board?board=SPEC&epic=e1');
    expect(await screen.findByText('Épico: Auth')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Épico: Auth' })).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b2', 'e1'));
    await user.click(screen.getByRole('button', { name: 'Remover filtro do épico' }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
    expect(await screen.findByRole('button', { name: 'Épico: Todos os épicos' })).toBeInTheDocument();
  });

  it('chooses an epic from the selector, writing it to the URL and filtering the board (D3)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth, billing]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: auth.title }));
    render();
    await user.click(await screen.findByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.click(screen.getByRole('option', { name: auth.title }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1'));
    expect(await screen.findByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', 'e1'));
  });

  it('finds an epic by title in the selector, writes it to the URL and does not refetch the list (D2)', async () => {
    const listEpics = vi.spyOn(api, 'listEpics').mockResolvedValue([auth, billing]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: auth.title }));
    render();
    await user.click(await screen.findByRole('button', { name: 'Épico: Todos os épicos' }));
    expect(listEpics).toHaveBeenCalledTimes(1);

    await user.type(screen.getByRole('searchbox', { name: 'Buscar em Épico: Todos os épicos' }), 'github');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      auth.title,
    ]);
    expect(listEpics).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('option', { name: auth.title }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1'));
    expect(await screen.findByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
    expect(listEpics).toHaveBeenCalledTimes(1);
  });

  it('lists "Todos os épicos" first and only non-archived epics with cards, newest first (D2)', async () => {
    const archived = makeEpicSummary({ id: 'old', title: 'Arquivado', cards_total: 4, archived_at: '2026-10-25T10:00:00Z' });
    const planning = makeEpicSummary({ id: 'planning', title: 'Em planejamento', cards_total: 0 });
    vi.spyOn(api, 'listEpics').mockResolvedValue([billing, archived, planning, auth]);
    render();
    await user.click(await screen.findByRole('button', { name: 'Épico: Todos os épicos' }));
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      auth.title,
      billing.title,
    ]);
  });

  it('returns to "Todos os épicos" when all epics are chosen', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth, billing]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: auth.title }));
    render('/projects/p1/board?epic=e1');
    await user.click(await screen.findByRole('button', { name: `Épico: ${auth.title}` }));
    await user.click(screen.getByRole('option', { name: 'Todos os épicos' }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
    expect(await screen.findByRole('button', { name: 'Épico: Todos os épicos' })).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', undefined));
  });

  it('restores the previous epic when the browser goes back (D3)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth, billing]);
    vi.spyOn(api, 'getEpic').mockImplementation(async (_projectId, id) =>
      makeEpic(id === billing.id ? { id: billing.id, title: billing.title } : { id: auth.id, title: auth.title }),
    );
    renderWithBack();
    await user.click(await screen.findByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.click(screen.getByRole('option', { name: auth.title }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1'));

    await user.click(await screen.findByRole('button', { name: `Épico: ${auth.title}` }));
    await user.click(screen.getByRole('option', { name: billing.title }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e2'));

    await user.click(screen.getByRole('button', { name: 'Voltar' }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?epic=e1'));
    expect(await screen.findByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
  });

  it('keeps the epic filter when switching boards (D3)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: auth.title }));
    render('/projects/p1/board?epic=e1');
    await screen.findByRole('button', { name: `Épico: ${auth.title}` });
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    await user.click(await screen.findByRole('option', { name: /Speckit/ }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC&epic=e1'));
    expect(screen.getByRole('button', { name: `Épico: ${auth.title}` })).toBeInTheDocument();
  });

  it('shows the title from getEpic for a filtered epic that left the active list (D5)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth]);
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'gone', title: 'Épico antigo' }));
    render('/projects/p1/board?epic=gone');
    const trigger = await screen.findByRole('button', { name: 'Épico: Épico antigo' });
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', 'gone'));
    await user.click(trigger);
    expect(screen.queryByRole('option', { name: 'Épico antigo' })).not.toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Todos os épicos' })).toHaveAttribute('aria-selected', 'false');
  });

  it('keeps the selector visible with only "Todos os épicos" without active epics', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([
      makeEpicSummary({ id: 'planning', title: 'Em planejamento', cards_total: 0 }),
      makeEpicSummary({ id: 'old', title: 'Arquivado', cards_total: 2, archived_at: '2026-10-25T10:00:00Z' }),
    ]);
    render();
    await user.click(await screen.findByRole('button', { name: 'Épico: Todos os épicos' }));
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual(['Todos os épicos']);
  });
});

// D13: the user's own queued cards will not start while their runner is offline.
describe('BoardPage runner offline banner', () => {
  const mine = makeCard({ id: 'q1', title: 'Card meu', status: 'queued', requested_by: { id: 'u1', name: 'Alice' } });
  const theirs = makeCard({ id: 'q2', title: 'Card do Bruno', status: 'queued', requested_by: { id: 'u2', name: 'Bruno' } });
  const offline = makeRunner({ online: false });

  beforeEach(() => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([main]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ id: 'u1' }));
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([offline]);
  });

  const renderBoard = (cards: TaskCard[], client?: QueryClient) => {
    vi.spyOn(api, 'getBoard').mockResolvedValue(cards);
    return renderWithProviders(withProject(<BoardPage />), {
      client,
      route: '/projects/p1/board',
      path: '/projects/:projectId/board',
    });
  };

  it('shows the banner with a link to /runner for an own queued card while the runner is offline', async () => {
    renderBoard([mine, theirs]);
    const banner = await screen.findByTestId('runner-offline-banner');
    expect(banner).toHaveTextContent(RUNNER_OFFLINE_TEXT);
    expect(within(banner).getByRole('link', { name: RUNNER_OFFLINE_LINK })).toHaveAttribute('href', '/runner');
    expect(screen.getByText('Aguardando seu runner')).toBeInTheDocument();
    const colleague = screen.getByText('Aguardando runner de Bruno');
    expect(colleague.closest('a')).toBeNull();
    // The banner shares the Board's query: one fetch, and the same card events update both.
    expect(api.getBoard).toHaveBeenCalledTimes(1);
  });

  it('does not show it for a card waiting for a slot', async () => {
    renderBoard([{ ...mine, status: 'waiting_slot' }]);
    expect(await screen.findByText('Card meu')).toBeInTheDocument();
    await waitFor(() => expect(api.getMyRunners).toHaveBeenCalled());
    expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument();
  });

  it('does not show it without own queued cards, even with the runner offline', async () => {
    renderBoard([theirs]);
    expect(await screen.findByText('Aguardando runner de Bruno')).toBeInTheDocument();
    expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument();
  });

  it('does not show it while a runner of the user is online', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    renderBoard([mine]);
    expect(await screen.findByText('Aguardando seu runner')).toBeInTheDocument();
    await waitFor(() => expect(api.getMyRunners).toHaveBeenCalled());
    expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument();
  });

  it('goes away without a reload when the runner comes back and the card leaves queued', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderBoard([mine], client);
    expect(await screen.findByTestId('runner-offline-banner')).toBeInTheDocument();

    act(() => {
      client.setQueryData(queryKeys.myRunners, [makeRunner()]);
      applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: { ...mine, status: 'running' } });
    });
    await waitFor(() => expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument());
    expect(screen.getByText('Executando')).toBeInTheDocument();
  });

  // Epic 3a00a718, D12: with a runner online, the own cards wait for the project's clone, not for a runner.
  it('tells a card waiting for the clone from one waiting for a runner', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    renderBoard([{ ...mine, status: 'waiting_clone' }]);
    const banner = await screen.findByTestId('clone-missing-banner');
    expect(banner).toHaveTextContent(CLONE_MISSING_TEXT);
    expect(within(banner).getByRole('link', { name: CLONE_MISSING_LINK })).toHaveAttribute(
      'href',
      '/projects/p1/settings',
    );
    expect(screen.getByText('Aguardando clone')).toBeInTheDocument();
    expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument();
  });

  it('reopens the clone confirmation from the banner while the request waits', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    vi.spyOn(api, 'getBoard').mockResolvedValue([{ ...mine, status: 'waiting_clone' }]);
    vi.spyOn(api, 'getPendingClone').mockResolvedValue({
      request_id: 'req-1',
      project_id: 'p1',
      project_name: 'Demo',
      repo: 'acme/demo',
      machines: [],
      runner_id: null,
      created_at: '2026-11-17T12:00:00Z',
    });
    const reviewClone = vi.fn();
    renderWithProviders(
      <ProjectContext.Provider value={{ project: makeProject(), connected: true, openCard: () => {}, reviewClone }}>
        <BoardPage />
      </ProjectContext.Provider>,
      { route: '/projects/p1/board', path: '/projects/:projectId/board' },
    );
    await user.click(await screen.findByRole('button', { name: CLONE_REVIEW_LABEL }));
    expect(reviewClone).toHaveBeenCalled();
  });

  // RF-26, RF-28: the persistent warning asks every online machine of the user to scan its root now.
  it('"Verificar agora" in the clone banner rescans the online machines', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner(),
      makeRunner({ id: 'r2', name: 'desktop' }),
      makeRunner({ id: 'r3', name: 'off', online: false }),
    ]);
    const rescan = vi.spyOn(api, 'rescanRunner').mockResolvedValue({} as never);
    renderBoard([{ ...mine, status: 'waiting_clone' }]);
    const banner = await screen.findByTestId('clone-missing-banner');
    await user.click(within(banner).getByRole('button', { name: CLONE_RESCAN_LABEL }));
    await waitFor(() => expect(rescan).toHaveBeenCalledTimes(2));
    expect(rescan).toHaveBeenCalledWith('r1');
    expect(rescan).toHaveBeenCalledWith('r2');
  });

  it('does not show the clone banner for a colleague\'s card waiting for the clone', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    renderBoard([{ ...theirs, status: 'waiting_clone' }]);
    expect(await screen.findByText('Aguardando clone')).toBeInTheDocument();
    expect(screen.queryByTestId('clone-missing-banner')).not.toBeInTheDocument();
  });

  it('goes away when the own card leaves queued even before the runner list refreshes', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderBoard([mine], client);
    expect(await screen.findByTestId('runner-offline-banner')).toBeInTheDocument();

    act(() => applyServerEvent(client, 'p1', { type: 'CARD_UPDATED', card: { ...mine, status: 'running' } }));
    await waitFor(() => expect(screen.queryByTestId('runner-offline-banner')).not.toBeInTheDocument());
  });
});
