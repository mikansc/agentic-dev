import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { Link, Route, Routes, useNavigate } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeBoardColumns, makeCard, makeEpic, makeMe, makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { TaskCard } from '../../types/api';
import { Board } from '../kanban/Board';
import { useProjectContext } from './ProjectContext';
import { ProjectLayout } from './ProjectLayout';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
  vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
  vi.spyOn(api, 'getRepositoryAccess').mockResolvedValue({ access: 'granted', repositories: [] });
  vi.spyOn(api, 'getPendingClone').mockResolvedValue(null);
  vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
  vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
  vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
  vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
  vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
  vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
  vi.spyOn(api, 'getCardChain').mockResolvedValue({
    card_id: 'c1',
    column: 'backlog',
    column_name: 'Backlog',
    card_status: 'idle',
    current_job_id: null,
    resume_step_index: null,
    isolated_step_index: null,
    steps: [],
  });
});

afterEach(() => vi.restoreAllMocks());

vi.mock('../../hooks/useWebSocket', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../hooks/useWebSocket')>();
  return { ...actual, useWebSocket: () => ({ connected: true }) };
});

vi.mock('../../hooks/useRecentProjects', () => ({
  useRecentProjects: () => ({ ready: false, touch: vi.fn(), remove: vi.fn() }),
}));

function productionClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        retryDelay: 0,
        refetchOnWindowFocus: false,
      },
    },
  });
}

function axiosError(status: number, code: string) {
  return new AxiosError(
    `Request failed with status code ${status}`,
    AxiosError.ERR_BAD_REQUEST,
    undefined,
    undefined,
    {
      status,
      statusText: String(status),
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: { detail: { code, message: 'Erro' } },
    },
  );
}

function location() {
  return screen.getByTestId('location');
}

function TriggerHarness({ card }: { card: TaskCard }) {
  const { openCard } = useProjectContext();
  const navigate = useNavigate();
  return (
    <>
      <button type="button" onClick={() => openCard(card)}>
        Abrir card
      </button>
      <button type="button" onClick={() => void navigate(-1)}>
        Voltar
      </button>
    </>
  );
}

function renderInProject(
  element: React.ReactElement,
  route = '/projects/p1/board',
  client = productionClient(),
) {
  return renderWithProviders(
    <Routes>
      <Route path="/" element={<p>Início</p>} />
      <Route path="/projects/:projectId" element={<ProjectLayout />}>
        <Route path="board" element={element} />
        <Route path="finished" element={element} />
      </Route>
    </Routes>,
    { route, client },
  );
}

describe('CardDrawer (?card=<key>) in ProjectLayout', () => {
  it('opens by click using replace, preserves other params, skips extra fetch, and Back leaves the page', async () => {
    const card = makeCard({ id: 'c1', key: 'SPEC-1', title: 'Escrever spec' });
    const getCardByKey = vi.spyOn(api, 'getCardByKey');
    renderWithProviders(
      <Routes>
        <Route path="/" element={<Link to="/projects/p1/board?board=SPEC&epic=e1">Ir para o quadro</Link>} />
        <Route path="/projects/:projectId" element={<ProjectLayout />}>
          <Route path="board" element={<TriggerHarness card={card} />} />
        </Route>
      </Routes>,
      { route: '/', client: productionClient() },
    );

    await user.click(screen.getByRole('link', { name: 'Ir para o quadro' }));
    await user.click(await screen.findByRole('button', { name: 'Abrir card' }));

    expect(await screen.findByRole('dialog', { name: 'SPEC-1 · Escrever spec' })).toBeInTheDocument();
    expect(location()).toHaveAttribute('data-search', '?board=SPEC&epic=e1&card=SPEC-1');
    expect(getCardByKey).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Fechar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(location()).toHaveAttribute('data-search', '?board=SPEC&epic=e1');
    expect(getCardByKey).not.toHaveBeenCalled();

    // Open and close used `replace`, so navigating back exits the board instead of reopening.
    await user.click(screen.getByRole('button', { name: 'Voltar' }));
    await waitFor(() => expect(location()).toHaveTextContent('/'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('resolves ?card=<key> on load (including archived cards) without changing the active board', async () => {
    const archived = makeCard({
      id: 'f1',
      board_id: 'b2',
      key: 'DE-9',
      title: 'Card arquivado',
      is_archived: true,
      archived_at: '2026-12-01T12:00:00Z',
    });
    const getCardByKey = vi.spyOn(api, 'getCardByKey').mockResolvedValue(archived);

    renderInProject(<p>Conteúdo do quadro</p>, '/projects/p1/board?board=AD&card=DE-9');

    const dialog = await screen.findByRole('dialog', { name: 'DE-9 · Card arquivado' });
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveTextContent('Arquivado');
    expect(getCardByKey).toHaveBeenCalledWith('p1', 'DE-9');
    expect(location()).toHaveAttribute('data-search', '?board=AD&card=DE-9');
  });

  it('shows "Card não encontrado", clears card param and cache on 404 without retrying', async () => {
    const getCardByKey = vi.spyOn(api, 'getCardByKey').mockRejectedValue(axiosError(404, 'card_not_found'));
    const client = productionClient();

    renderInProject(<p>Quadro</p>, '/projects/p1/board?board=AD&card=MISSING-99', client);

    expect(await screen.findByTestId('toast')).toHaveTextContent('Card não encontrado');
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?board=AD'));
    expect(getCardByKey).toHaveBeenCalledTimes(1);
    expect(client.getQueryCache().find({ queryKey: queryKeys.cardByKey('p1', 'MISSING-99'), exact: true })).toBeUndefined();
  });

  it('shows error toast and keeps ?card= on non-404 errors without retrying', async () => {
    const getCardByKey = vi.spyOn(api, 'getCardByKey').mockRejectedValue(axiosError(500, 'internal_error'));

    renderInProject(<p>Quadro</p>, '/projects/p1/finished?q=auth&card=AD-5');

    expect(await screen.findByTestId('toast')).toBeInTheDocument();
    expect(screen.getByTestId('toast')).not.toHaveTextContent('Card não encontrado');
    expect(location()).toHaveAttribute('data-search', '?q=auth&card=AD-5');
    expect(getCardByKey).toHaveBeenCalledTimes(1);
  });

  it('does not reopen the drawer after closing when the board refetches (regression)', async () => {
    const card = makeCard({ id: 'c1', board_id: 'b1', key: 'AD-1', title: 'Card no quadro' });
    const getBoard = vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getCardByKey').mockResolvedValue(card);
    const client = productionClient();

    function BoardHarness() {
      const { openCard } = useProjectContext();
      return <Board projectId="p1" boardId="b1" onOpenCard={openCard} />;
    }

    renderInProject(<BoardHarness />, '/projects/p1/board?card=AD-1', client);

    expect(await screen.findByRole('dialog', { name: 'AD-1 · Card no quadro' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Fechar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(location()).toHaveAttribute('data-search', '');

    await act(async () => {
      await client.invalidateQueries({ queryKey: queryKeys.board('p1', 'b1') });
    });
    await waitFor(() => expect(getBoard).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(location()).toHaveAttribute('data-search', '');
  });

  it('auto-closes and clears ?card= when the card disappears from the board cache (regression)', async () => {
    const card = makeCard({ id: 'c1', board_id: 'b1', key: 'AD-1', title: 'Card removido' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    vi.spyOn(api, 'getCardByKey').mockResolvedValue(card);
    const client = productionClient();

    function BoardHarness() {
      const { openCard } = useProjectContext();
      return <Board projectId="p1" boardId="b1" onOpenCard={openCard} />;
    }

    renderInProject(<BoardHarness />, '/projects/p1/board?board=SPEC&card=AD-1', client);

    expect(await screen.findByRole('dialog', { name: 'AD-1 · Card removido' })).toBeInTheDocument();

    act(() => {
      client.setQueryData(queryKeys.board('p1', 'b1'), []);
    });

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(location()).toHaveAttribute('data-search', '?board=SPEC');
  });

  it('rewrites ?card= with replace when a moved card changes key in cache without refetching', async () => {
    const card = makeCard({ id: 'c1', board_id: 'b1', key: 'AD-1', title: 'Card movido', updated_at: '2026-12-01T00:00:00Z' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    const getCardByKey = vi.spyOn(api, 'getCardByKey').mockResolvedValue(card);
    const client = productionClient();

    function BoardHarness() {
      const { openCard } = useProjectContext();
      return <Board projectId="p1" boardId="b1" onOpenCard={openCard} />;
    }

    renderInProject(<BoardHarness />, '/projects/p1/board?card=AD-1', client);
    expect(await screen.findByRole('dialog', { name: 'AD-1 · Card movido' })).toBeInTheDocument();
    expect(getCardByKey).toHaveBeenCalledTimes(1);

    act(() => {
      client.setQueryData(queryKeys.board('p1', 'b1'), [
        { ...card, board_id: 'b2', key: 'SPEC-4', updated_at: '2026-12-01T00:01:00Z' },
      ]);
    });

    expect(await screen.findByRole('dialog', { name: 'SPEC-4 · Card movido' })).toBeInTheDocument();
    await waitFor(() => expect(location()).toHaveAttribute('data-search', '?card=SPEC-4'));
    expect(getCardByKey).toHaveBeenCalledTimes(1);
  });

  it('restores focus to the clicked card when closing the drawer', async () => {
    const card = makeCard({ id: 'c1', board_id: 'b1', key: 'AD-1', title: 'Card foco' });
    vi.spyOn(api, 'getBoard').mockResolvedValue([card]);
    const client = productionClient();

    function BoardHarness() {
      const { openCard } = useProjectContext();
      return <Board projectId="p1" boardId="b1" onOpenCard={openCard} />;
    }

    renderInProject(<BoardHarness />, '/projects/p1/board', client);

    const cardElement = await screen.findByTestId('card-c1');
    await user.click(cardElement);
    expect(await screen.findByRole('dialog', { name: 'AD-1 · Card foco' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Fechar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(cardElement).toHaveFocus();
  });
});
