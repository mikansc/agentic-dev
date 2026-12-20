import { useState } from 'react';
import { screen, waitFor, within } from '@testing-library/react';
import { api } from '../services/api';
import { makeAppSettings, makeBoardColumns, makeCard, makeProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import type { Project, TaskCard } from '../types/api';
import { ProjectContext } from '../components/layout/ProjectContext';
import { LogViewer } from '../components/terminal/LogViewer';
import { FinishedPage } from './FinishedPage';

let user: ReturnType<typeof setupUser>;

function Harness({ project = makeProject() }: { project?: Project }) {
  const [open, setOpen] = useState<TaskCard | null>(null);
  return (
    <ProjectContext.Provider value={{ project, connected: true, openCard: setOpen }}>
      <FinishedPage />
      {open && <LogViewer key={open.id} card={open} onClose={() => setOpen(null)} />}
    </ProjectContext.Provider>
  );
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
  vi.spyOn(api, 'getCardHandoffs').mockResolvedValue({ producers: [], columns: [] });
});

afterEach(() => vi.restoreAllMocks());

describe('FinishedPage', () => {
  it('requests the first page with PAGE_SIZE, shows LoadingState and announces the total', async () => {
    const list = vi.spyOn(api, 'listArchivedCards').mockResolvedValue({
      items: [archived(), archived({ id: 'c2', key: 'DE-2', title: 'Segunda entrega' })],
      total: 2,
      next_offset: null,
    });
    renderWithProviders(<Harness />);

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
    renderWithProviders(<Harness />);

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
    renderWithProviders(<Harness />);

    expect(await screen.findByText('Nenhum card finalizado')).toBeInTheDocument();
    expect(screen.getByTestId('finished-total')).toHaveTextContent('0 cards finalizados');
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('shows an accessible error state and retries', async () => {
    const list = vi
      .spyOn(api, 'listArchivedCards')
      .mockRejectedValueOnce(new Error('Sem conexão'))
      .mockResolvedValueOnce({ items: [archived()], total: 1, next_offset: null });
    renderWithProviders(<Harness />);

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
    renderWithProviders(<Harness />);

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
      columns: [
        {
          column_key: 'doing',
          column_name: 'Doing',
          latest: {
            id: 'h1',
            column_key: 'doing',
            column_name: 'Doing',
            version: 1,
            origin: 'agent',
            agent_run_id: null,
            edited_by: null,
            created_at: '2026-12-01T12:00:00Z',
            content: { summary: 'Handoff final', decisions: [], pending: [], risks: [] },
          },
          versions: [{ version: 1, origin: 'agent', created_at: '2026-12-01T12:00:00Z' }],
        },
      ],
    });
    renderWithProviders(<Harness />);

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
    renderWithProviders(<Harness />);

    const cardButton = await screen.findByRole('button', { name: /DE-1/ });
    await user.click(cardButton);
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(cardButton).toHaveFocus();
  });
});
