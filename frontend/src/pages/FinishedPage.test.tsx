import { useState } from 'react';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { useLocation, useNavigationType } from 'react-router';
import { api } from '../services/api';
import { makeAppSettings, makeBoardColumns, makeCard, makeEpic, makeProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import { FINISHED_SEARCH_DEBOUNCE_MS } from '../hooks/useFinishedFilters';
import type { ArchivedCardFilters, ArchivedCardPage, Project, TaskCard } from '../types/api';
import { ProjectContext } from '../components/layout/ProjectContext';
import { LogViewer } from '../components/terminal/LogViewer';
import { FinishedPage } from './FinishedPage';

let user: ReturnType<typeof setupUser>;

function NavigationProbe() {
  const location = useLocation();
  const navigationType = useNavigationType();
  return (
    <output data-testid="navigation" data-search={location.search} data-type={navigationType}>
      {location.search}
    </output>
  );
}

function Harness({ project = makeProject() }: { project?: Project }) {
  const [open, setOpen] = useState<TaskCard | null>(null);
  return (
    <ProjectContext.Provider value={{ project, connected: true, openCard: setOpen }}>
      <FinishedPage />
      <NavigationProbe />
      {open && <LogViewer key={open.id} card={open} onClose={() => setOpen(null)} />}
    </ProjectContext.Provider>
  );
}

const ROUTE = '/projects/p1/finished';
const EPIC_ACTIVE = '11111111-1111-4111-8111-111111111111';
const EPIC_ARCHIVED = '22222222-2222-4222-8222-222222222222';
const USER_ID = '33333333-3333-4333-8333-333333333333';
const tz = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function filterOptions(overrides: Partial<ArchivedCardFilters> = {}): ArchivedCardFilters {
  return {
    epics: [
      { id: EPIC_ACTIVE, title: 'Autenticação', archived: false },
      { id: EPIC_ARCHIVED, title: 'Legado', archived: true },
    ],
    requesters: [{ id: USER_ID, name: 'Ana' }],
    has_unrequested: true,
    ...overrides,
  };
}

function locationParams() {
  return new URLSearchParams(screen.getByTestId('navigation').getAttribute('data-search') ?? '');
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

const archived = (overrides: Partial<TaskCard> = {}) =>
  makeCard({
    id: 'c1',
    key: 'DE-1',
    title: 'Entrega final',
    is_archived: true,
    archived_at: '2026-12-01T13:45:00Z',
    ...overrides,
  });

beforeEach(() => {
  user = setupUser();
  document.title = '';
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
  vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
  vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
  vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
  vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
  vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
  vi.spyOn(api, 'getCardChain').mockResolvedValue({
    card_id: 'c1',
    column: 'production',
    column_name: 'Produção',
    card_status: 'success',
    current_job_id: null,
    resume_step_index: null,
    isolated_step_index: null,
    steps: [],
  });
  vi.spyOn(api, 'getCardHandoffs').mockResolvedValue({ producers: [], agents: [] });
  vi.spyOn(api, 'getArchivedCardFilters').mockResolvedValue({
    epics: [],
    requesters: [],
    has_unrequested: false,
  });
});

afterEach(() => vi.restoreAllMocks());

describe('FinishedPage', () => {
  it('requests the first page with PAGE_SIZE, shows LoadingState and announces the total', async () => {
    const list = vi.spyOn(api, 'listArchivedCards').mockResolvedValue({
      items: [archived(), archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
      total: 2,
      next_offset: null,
    });
    renderWithProviders(<Harness />, { route: ROUTE });

    expect(screen.getByText('Carregando cards finalizados…')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith('p1', { limit: 30, offset: 0 });
    const total = screen.getByTestId('finished-total');
    expect(total).toHaveTextContent('2 cards finalizados');
    expect(total).toHaveAttribute('aria-live', 'polite');
    await waitFor(() => expect(document.title).toBe('Finalizados · Demo · Agentic Dev Control Plane'));
  });

  it('appends the next page, dedupes repeated cards and hides Carregar mais on the last page', async () => {
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({ items: [archived(), archived({ id: 'c2', key: 'DE-2' })], total: 3, next_offset: 30 })
      .mockResolvedValueOnce({
        items: [archived({ id: 'c2', key: 'DE-2' }), archived({ id: 'c3', key: 'DE-3', title: 'Terceira' })],
        total: 3,
        next_offset: null,
      });
    renderWithProviders(<Harness />, { route: ROUTE });

    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByRole('button', { name: /DE-3/ })).toBeInTheDocument();
    expect(list).toHaveBeenNthCalledWith(2, 'p1', { limit: 30, offset: 30 });
    expect(screen.getAllByRole('button', { name: /DE-2/ })).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /DE-/ })).toHaveLength(3);
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
    expect(screen.getByTestId('finished-total')).toHaveTextContent('3 cards finalizados');
  });

  it('shows its own empty state and no pagination when the project has no finalized card', async () => {
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [], total: 0, next_offset: null });
    renderWithProviders(<Harness />, { route: ROUTE });

    expect(await screen.findByText('Nenhum card finalizado')).toBeInTheDocument();
    expect(screen.getByTestId('finished-total')).toHaveTextContent('0 cards finalizados');
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('shows an accessible error state and retries', async () => {
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockRejectedValueOnce(new Error('Sem conexão'))
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: ROUTE });

    expect(await screen.findByRole('alert')).toHaveTextContent('Sem conexão');
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));
    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('keeps the loaded grid and retries only the failed next page', async () => {
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({
        items: [archived(), archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
        total: 3,
        next_offset: 30,
      })
      .mockRejectedValueOnce(new Error('Falha na próxima página'))
      .mockResolvedValueOnce({
        items: [archived({ id: 'c3', key: 'DE-3', title: 'Terceira entrega' })],
        total: 3,
        next_offset: null,
      });
    renderWithProviders(<Harness />, { route: ROUTE });

    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha na próxima página');
    expect(screen.getByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /DE-2/ })).toBeInTheDocument();
    expect(screen.getByTestId('finished-total')).toHaveTextContent('3 cards finalizados');

    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));

    expect(await screen.findByRole('button', { name: /DE-3/ })).toBeInTheDocument();
    expect(list).toHaveBeenNthCalledWith(2, 'p1', { limit: 30, offset: 30 });
    expect(list).toHaveBeenNthCalledWith(3, 'p1', { limit: 30, offset: 30 });
    expect(list).toHaveBeenCalledTimes(3);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('opens the archived card in the read-only LogViewer and returns focus on close', async () => {
    const card = archived({
      id: 'c1',
      key: 'DE-7',
      title: 'Entrega arquivada',
      column: 'production',
      status: 'success',
      last_summary: 'Resumo da entrega',
      pr_url: 'https://github.com/acme/demo/pull/7',
      github_issue_number: 42,
      archived_at: '2026-12-01T13:45:00Z',
    });
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [card], total: 1, next_offset: null });
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([
      { job_id: 'j', column: 'doing', seq: 1, stream: 'stdout', chunk: 'linha do log final\n', created_at: '' },
    ]);
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue({
      // "review" has no handoff yet, so Criar handoff would be offered if the card were editable.
      producers: [
        { key: 'doing', name: 'Doing' },
        { key: 'review', name: 'Review' },
      ],
      agents: [
        {
          key: 'column:doing',
          agent_id: null,
          agent_name: null,
          column_key: 'doing',
          column_name: 'Doing',
          editable_extras: [],
          latest: {
            id: 'h1',
            column_key: 'doing',
            column_name: 'Doing',
            version: 1,
            origin: 'agent',
            agent_run_id: null,
            seq: 1,
            agent_id: null,
            agent_name: null,
            agent_version: null,
            edited_by: null,
            created_at: '2026-12-01T12:00:00Z',
            content: { summary: 'Handoff final', decisions: [], pending: [], risks: [] },
            refs: null,
          },
          versions: [
            { seq: 1, version: 1, origin: 'agent', created_at: '2026-12-01T12:00:00Z', agent_name: null, agent_version: null },
          ],
        },
      ],
    });
    renderWithProviders(<Harness />, { route: ROUTE });

    const cardButton = await screen.findByRole('button', { name: /DE-7/ });
    await user.click(cardButton);

    const dialog = await screen.findByRole('dialog', { name: 'DE-7 · Entrega arquivada' });
    expect(within(dialog).getByText('Arquivado')).toBeInTheDocument();
    expect(within(dialog).getByText('Resumo da entrega')).toBeInTheDocument();
    expect(within(dialog).getByRole('link', { name: 'Pull request' })).toHaveAttribute(
      'href',
      'https://github.com/acme/demo/pull/7',
    );
    expect(within(dialog).getByRole('link', { name: 'Closes #42' })).toHaveAttribute(
      'href',
      'https://github.com/acme/demo/issues/42',
    );
    for (const action of [
      /editar/i,
      /excluir/i,
      /mover para outro quadro/i,
      /executar agentes/i,
      /confirmar deploy e arquivar/i,
      /interromper/i,
      /cancelar espera/i,
      /tentar novamente/i,
    ]) {
      expect(within(dialog).queryByRole('button', { name: action })).not.toBeInTheDocument();
    }

    await user.click(within(dialog).getByRole('tab', { name: 'Logs' }));
    expect(await within(dialog).findByText('linha do log final')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('tab', { name: 'Handoff' }));
    expect(await within(dialog).findByText('Handoff final')).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /criar handoff/i })).not.toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(cardButton).toHaveFocus();
  });

  it('returns focus to the card when closed with the close button', async () => {
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: ROUTE });

    const cardButton = await screen.findByRole('button', { name: /DE-1/ });
    await user.click(cardButton);
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(cardButton).toHaveFocus();
  });


  it('restores the filters from the URL and queries the server once with normalized params', async () => {
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    const { client } = renderWithProviders(<Harness />, {
      route: `${ROUTE}?q=login&from=2026-12-01&to=2026-12-10&epic=${EPIC_ACTIVE}&user=${USER_ID}&card=c9`,
    });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(1);
    expect(list).toHaveBeenCalledWith('p1', {
      q: 'login',
      from: '2026-12-01',
      to: '2026-12-10',
      tz: tz(),
      epic_id: EPIC_ACTIVE,
      requested_by_id: USER_ID,
      limit: 30,
      offset: 0,
    });
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toHaveValue('login');
    expect(screen.getByLabelText('De')).toHaveValue('2026-12-01');
    expect(screen.getByLabelText('Até')).toHaveValue('2026-12-10');
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: 'Épico' })).toHaveValue(EPIC_ACTIVE);
      expect(screen.getByRole('combobox', { name: 'Usuário' })).toHaveValue(USER_ID);
    });

    const keys = client
      .getQueryCache()
      .findAll({ queryKey: ['archivedCards'] })
      .map((query) => query.queryKey);
    expect(keys).toHaveLength(1);
    expect(keys[0]).toHaveLength(3);
    expect(keys[0]?.[2]).not.toHaveProperty('card');
  });

  it('combines filters, returns to the first page on each change and preserves card, board and epic', async () => {
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({ items: [archived()], total: 2, next_offset: 30 })
      .mockResolvedValueOnce({
        items: [archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
        total: 2,
        next_offset: null,
      })
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null })
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?card=c9&board=b1&epic=${EPIC_ARCHIVED}` });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByRole('button', { name: /DE-2/ })).toBeInTheDocument();
    expect(list).toHaveBeenNthCalledWith(2, 'p1', { epic_id: EPIC_ARCHIVED, limit: 30, offset: 30 });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Usuário' }), USER_ID);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(3));
    expect(list).toHaveBeenNthCalledWith(3, 'p1', {
      epic_id: EPIC_ARCHIVED,
      requested_by_id: USER_ID,
      limit: 30,
      offset: 0,
    });
    await waitFor(() => expect(screen.getByTestId('finished-total')).toHaveTextContent('1 card finalizado'));
    await waitFor(() => {
      const params = locationParams();
      expect(params.get('card')).toBe('c9');
      expect(params.get('board')).toBe('b1');
      expect(params.get('epic')).toBe(EPIC_ARCHIVED);
      expect(params.get('user')).toBe(USER_ID);
    });

    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-12-01' } });
    await waitFor(() => expect(list).toHaveBeenCalledTimes(4));
    expect(list).toHaveBeenNthCalledWith(4, 'p1', {
      from: '2026-12-01',
      tz: tz(),
      epic_id: EPIC_ARCHIVED,
      requested_by_id: USER_ID,
      limit: 30,
      offset: 0,
    });
    await waitFor(() => expect(locationParams().get('from')).toBe('2026-12-01'));
    expect(locationParams().get('card')).toBe('c9');
    expect(locationParams().get('board')).toBe('b1');
  });

  it('restarts from the first page when returning to a previously paginated filter', async () => {
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({ items: [archived()], total: 2, next_offset: 30 })
      .mockResolvedValueOnce({
        items: [archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
        total: 2,
        next_offset: null,
      })
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null })
      .mockResolvedValueOnce({ items: [archived()], total: 2, next_offset: 30 })
      .mockResolvedValueOnce({
        items: [archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
        total: 2,
        next_offset: null,
      });
    renderWithProviders(<Harness />, { route: ROUTE });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByRole('button', { name: /DE-2/ })).toBeInTheDocument();
    expect(list).toHaveBeenNthCalledWith(2, 'p1', { limit: 30, offset: 30 });

    const requester = screen.getByRole('combobox', { name: 'Usuário' });
    await user.selectOptions(requester, USER_ID);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(screen.getByTestId('finished-total')).toHaveTextContent('1 card finalizado'));

    await user.selectOptions(requester, '');
    await waitFor(() => expect(list).toHaveBeenCalledTimes(4));
    expect(list).toHaveBeenNthCalledWith(4, 'p1', { limit: 30, offset: 0 });
    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /DE-2/ })).not.toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(4);
  });

  it('keeps ?user=none selected before the options resolve and when has_unrequested is false', async () => {
    const options = deferred<ArchivedCardFilters>();
    vi.mocked(api.getArchivedCardFilters).mockReturnValue(options.promise);
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?user=none` });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith('p1', { requested_by_id: 'none', limit: 30, offset: 0 });
    const requester = screen.getByRole('combobox', { name: 'Usuário' });
    expect(requester).toHaveValue('none');
    expect(requester).toHaveDisplayValue('Sem usuário');

    await act(async () => {
      options.resolve(filterOptions({ has_unrequested: false }));
      await options.promise;
    });
    const resolved = screen.getByRole('combobox', { name: 'Usuário' });
    expect(resolved).toHaveValue('none');
    expect(resolved).toHaveDisplayValue('Sem usuário');
  });

  it('shows the inverted-range message, keeps the fields and leaves the period out of the request', async () => {
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?from=2026-12-20&to=2026-12-10` });

    const message = await screen.findByText('A data inicial é posterior à final');
    expect(screen.getByLabelText('De')).toHaveValue('2026-12-20');
    expect(screen.getByLabelText('Até')).toHaveValue('2026-12-10');
    expect(screen.getByLabelText('De')).toHaveAttribute('aria-describedby', message.id);
    expect(screen.getByLabelText('Até')).toHaveAttribute('aria-describedby', message.id);
    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith('p1', { limit: 30, offset: 0 });
  });

  it('shows the filter empty state with Limpar filtros and clears filters preserving other params', async () => {
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({ items: [], total: 0, next_offset: null })
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?q=nao-existe&card=c9&board=b1&epic=${EPIC_ARCHIVED}` });

    expect(await screen.findByText('Nenhum card encontrado')).toBeInTheDocument();
    expect(screen.getByTestId('finished-total')).toHaveTextContent('0 cards finalizados');
    expect(screen.queryByText('Nenhum card finalizado')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Limpar filtros' }));
    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
    expect(list).toHaveBeenNthCalledWith(2, 'p1', { limit: 30, offset: 0 });
    await waitFor(() => {
      const params = locationParams();
      expect(params.get('card')).toBe('c9');
      expect(params.get('board')).toBe('b1');
      for (const key of ['q', 'from', 'to', 'epic', 'user']) expect(params.has(key)).toBe(false);
    });
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toHaveValue('');
  });

  it('shows the project empty state, not the filter empty state, when the project has no finalized card', async () => {
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [], total: 0, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?q=foo` });

    expect(await screen.findByText('Nenhum card finalizado')).toBeInTheDocument();
    expect(screen.queryByText('Nenhum card encontrado')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Limpar filtros' })).not.toBeInTheDocument();
  });

  it('does not claim the filter empty state while the filter options are still loading', async () => {
    vi.useFakeTimers();
    const options = deferred<ArchivedCardFilters>();
    const list = deferred<ArchivedCardPage>();
    vi.mocked(api.getArchivedCardFilters).mockReturnValue(options.promise);
    vi.spyOn(api, 'listArchivedCards').mockReturnValue(list.promise);
    renderWithProviders(<Harness />, { route: `${ROUTE}?q=foo` });

    expect(screen.getByText('Carregando cards finalizados…')).toBeInTheDocument();
    await act(async () => {
      list.resolve({ items: [], total: 0, next_offset: null });
      await list.promise;
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.queryByText('Nenhum card encontrado')).not.toBeInTheDocument();
    expect(screen.queryByText('Nenhum card finalizado')).not.toBeInTheDocument();
    expect(screen.getByText('Carregando cards finalizados…')).toBeInTheDocument();

    await act(async () => {
      options.resolve(filterOptions());
      await options.promise;
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByText('Nenhum card encontrado')).toBeInTheDocument();
  });

  it('falls back to the project empty state when the filter options endpoint fails', async () => {
    vi.mocked(api.getArchivedCardFilters).mockRejectedValue(new Error('sem opções'));
    vi.spyOn(api, 'listArchivedCards').mockResolvedValue({ items: [], total: 0, next_offset: null });
    renderWithProviders(<Harness />, { route: `${ROUTE}?q=foo` });

    expect(await screen.findByText('Nenhum card finalizado')).toBeInTheDocument();
    expect(screen.queryByText('Nenhum card encontrado')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Limpar filtros' })).not.toBeInTheDocument();
  });

  it('keeps the grid available when the filter options endpoint fails', async () => {
    vi.mocked(api.getArchivedCardFilters).mockRejectedValue(new Error('sem opções'));
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, { route: ROUTE });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('ignores malformed URL values and labels unknown UUIDs as not found', async () => {
    const unknownEpic = '99999999-9999-4999-8999-999999999999';
    const unknownUser = '88888888-8888-4888-8888-888888888888';
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValue({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />, {
      route: `${ROUTE}?q=login&from=2026-02-30&to=15-12-2026&epic=${unknownEpic}&user=${unknownUser}&card=c9`,
    });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    expect(screen.getByLabelText('De')).toHaveValue('');
    expect(screen.getByLabelText('Até')).toHaveValue('');
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toHaveValue('login');
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: 'Épico' })).toHaveDisplayValue('Épico não encontrado');
      expect(screen.getByRole('combobox', { name: 'Usuário' })).toHaveDisplayValue('Usuário não encontrado');
    });
    expect(list).toHaveBeenCalledWith('p1', {
      q: 'login',
      epic_id: unknownEpic,
      requested_by_id: unknownUser,
      limit: 30,
      offset: 0,
    });
  });
});

describe('FinishedPage search debounce', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    user = setupUser({ advanceTimers: vi.advanceTimersByTime });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('writes q to the URL after 400 ms with replace, preserves params and makes a single request', async () => {
    vi.mocked(api.getArchivedCardFilters).mockResolvedValue(filterOptions());
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockResolvedValueOnce({ items: [archived()], total: 2, next_offset: null })
      .mockResolvedValueOnce({
        items: [archived({ id: 'c2', key: 'DE-9', title: 'Login corrigido' })],
        total: 1,
        next_offset: null,
      });
    renderWithProviders(<Harness />, { route: `${ROUTE}?card=c9&board=b1&epic=${EPIC_ACTIVE}` });

    expect(await screen.findByRole('button', { name: /DE-1/ })).toBeInTheDocument();
    const navigation = screen.getByTestId('navigation');
    expect(navigation).toHaveAttribute('data-type', 'POP');

    await user.type(screen.getByRole('searchbox', { name: 'Buscar' }), 'login');
    await vi.advanceTimersByTimeAsync(FINISHED_SEARCH_DEBOUNCE_MS - 1);
    expect(list).toHaveBeenCalledTimes(1);
    expect(navigation).toHaveAttribute('data-type', 'POP');

    await vi.advanceTimersByTimeAsync(1);
    expect(await screen.findByRole('button', { name: /DE-9/ })).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
    expect(list).toHaveBeenNthCalledWith(2, 'p1', {
      q: 'login',
      epic_id: EPIC_ACTIVE,
      limit: 30,
      offset: 0,
    });
    expect(navigation).toHaveAttribute('data-type', 'REPLACE');
    const params = locationParams();
    expect(params.get('q')).toBe('login');
    expect(params.get('card')).toBe('c9');
    expect(params.get('board')).toBe('b1');
    expect(params.get('epic')).toBe(EPIC_ACTIVE);
    expect(screen.getByTestId('finished-total')).toHaveTextContent('1 card finalizado');
  });
});
