import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  CLONE_MISSING_LINK,
  CLONE_MISSING_TEXT,
  CLONE_REVIEW_LABEL,
  RUNNER_OFFLINE_LINK,
  RUNNER_OFFLINE_TEXT,
} from '../components/kanban/RunnerOfflineBanner';
import { applyServerEvent, queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import {
  makeBoard,
  makeBoardColumns,
  makeCard,
  makeEpic,
  makeMe,
  makeProject,
  makeRunner,
  renderWithProviders,
  withProject,
} from '../test/utils';
import type { TaskCard } from '../types/api';
import { ProjectContext } from '../components/layout/ProjectLayout';
import { BOARD_NOT_FOUND, BoardPage } from './BoardPage';

const main = makeBoard();
const spec = makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false, description: 'Fluxo speckit' });

const render = (route = '/projects/p1/board') =>
  renderWithProviders(withProject(<BoardPage />), { route, path: '/projects/:projectId/board' });
const location = () => screen.getByTestId('location');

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

  it('shows the default board without a query, and offers a new card even when empty', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    render();
    const selector = await screen.findByRole('combobox', { name: 'Quadro' });
    expect(selector).toHaveValue('b1');
    expect(within(selector).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Kanban - Demo (padrão)',
      'Speckit',
    ]);
    expect(api.getBoard).toHaveBeenCalledWith('p1', 'b1', undefined);
    await userEvent.click(screen.getByRole('button', { name: /novo card/i }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
  });

  it('shows the board of ?board= (any case) with its cards and keys', async () => {
    render('/projects/p1/board?board=spec');
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    expect(screen.getByText('SPEC-1')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Quadro' })).toHaveValue('b2');
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('falls back to the default board for an unknown prefix, dropping the query and saying so', async () => {
    render('/projects/p1/board?board=XYZ');
    expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
    expect(await screen.findByText('Setup auth')).toBeInTheDocument();
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
    await userEvent.click(screen.getByRole('button', { name: 'Fechar aviso' }));
    expect(screen.queryByText(BOARD_NOT_FOUND)).not.toBeInTheDocument();
  });

  it('switches boards with a history entry; the default board drops the query', async () => {
    render();
    const selector = await screen.findByRole('combobox', { name: 'Quadro' });
    await userEvent.selectOptions(selector, 'b2');
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
    expect(await screen.findByText('Escrever spec')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Quadro' }), 'b1');
    await waitFor(() => expect(location()).toHaveAttribute('data-search', ''));
  });

  it('creates new cards on the board shown, offering the epic on any board (feature 029)', async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ board_id: 'b2' }));
    render('/projects/p1/board?board=SPEC');
    await userEvent.click(await screen.findByRole('button', { name: /novo card/i }));
    expect(screen.getByLabelText(/épico/i)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/título/i), 'Nova spec');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Nova spec', description: '', epic_id: null, board_id: 'b2' });
  });

  it('filters by epic from ?epic= and removes the filter from its chip (feature 029)', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ id: 'e1', title: 'Auth' }));
    render('/projects/p1/board?board=SPEC&epic=e1');
    expect(await screen.findByText('Épico: Auth')).toBeInTheDocument();
    await waitFor(() => expect(api.getBoard).toHaveBeenCalledWith('p1', 'b2', 'e1'));
    await userEvent.click(screen.getByRole('button', { name: 'Remover filtro do épico' }));
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=SPEC'));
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
    await userEvent.click(await screen.findByRole('button', { name: CLONE_REVIEW_LABEL }));
    expect(reviewClone).toHaveBeenCalled();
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
