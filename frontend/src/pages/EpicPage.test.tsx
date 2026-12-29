import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeAppSettings, makeBoard, makeCard, makeEpic, makeMe } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { EpicUsage } from '../types/api';
import { EpicPage } from './EpicPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
  vi.spyOn(api, 'getEpicUsage').mockReturnValue(new Promise(() => {}));
});

const render = (route: string) =>
  renderWithProviders(withProject(<EpicPage />), { route, path: '/projects/:projectId/epics/:epicId/:tab?' });

afterEach(() => vi.restoreAllMocks());

describe('EpicPage (feature 029)', () => {
  it('announces the loading state while the epic loads', () => {
    vi.spyOn(api, 'getEpic').mockReturnValue(new Promise(() => {}));
    render('/projects/p1/epics/e1');

    expect(screen.getByText('Carregando épico…')).toHaveAttribute('role', 'status');
  });

  it('opens on the Produto tab with the PRD and its approval', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ title: 'Auth', prd: '## Requisitos\n\n- RF-01 Login' }));
    render('/projects/p1/epics/e1');

    expect(await screen.findByRole('heading', { name: 'Auth' })).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Produto', 'Técnico', 'Tarefas']);
    expect(screen.getByRole('tab', { name: 'Produto' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('RF-01 Login')).toBeInTheDocument();
    expect(screen.getByText(/PRD aprovado por admin/)).toBeInTheDocument();
    expect(screen.getByText('Planejamento')).toBeInTheDocument();
  });

  it('edits the PRD while planning', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ prd: 'old' }));
    const update = vi.spyOn(api, 'updateEpic').mockResolvedValue(makeEpic({ prd: 'old!' }));
    render('/projects/p1/epics/e1');
    await user.click(await screen.findByRole('button', { name: /editar prd/i }));
    await user.type(screen.getByLabelText('PRD'), '!');
    await user.click(screen.getByRole('button', { name: /salvar prd/i }));
    expect(update).toHaveBeenCalledWith('p1', 'e1', { prd: 'old!' });
  });

  it('does not offer editing the PRD after planning', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ status: 'executing' }));
    render('/projects/p1/epics/e1');
    await screen.findByText('Em execução');
    expect(screen.queryByRole('button', { name: /editar prd/i })).not.toBeInTheDocument();
  });

  it('shows the technical text migrated from the former phases', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ technical_summary: '## Estudos Técnicos\n\nSpike feito' }));
    render('/projects/p1/epics/e1/tecnico');
    expect(await screen.findByText('Spike feito')).toBeInTheDocument();
  });

  it('shows the progress of the cards and links to the Kanban filtered by the epic', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(
      makeEpic({ cards: [makeCard({ board_id: 'b2' }), makeCard({ id: 'c2', board_id: 'b2', is_archived: true })] }),
    );
    vi.spyOn(api, 'getEpicCardGenerationRun').mockResolvedValue(null);
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({
      total: 2,
      done: 1,
      by_column: [{ board_id: 'b2', board_name: 'Speckit', column: 'doing', column_name: 'Doing', count: 1 }],
      by_repository: [],
    });
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard(), makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false })]);
    render('/projects/p1/epics/e1/tarefas');

    expect(await screen.findByLabelText('1 de 2 cards concluídos')).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Cards por coluna' });
    expect(within(table).getByText('Doing')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole('link', { name: /abrir no kanban/i })).toHaveAttribute(
        'href',
        '/projects/p1/board?board=SPEC&epic=e1',
      ),
    );
  });

  const usage = (over: Partial<EpicUsage> = {}): EpicUsage => ({
    cost_usd: 3.5,
    tokens: { input: 100, output: 200, cache_read: 300, cache_write: 400, total: 1000 },
    runs: 3,
    no_data_runs: 0,
    ...over,
  });

  it('shows the total tokens and US$ of the epic in the header', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ title: 'Auth' }));
    const spy = vi.spyOn(api, 'getEpicUsage').mockResolvedValue(usage());
    render('/projects/p1/epics/e1');
    const line = await screen.findByLabelText('Consumo do épico');
    expect(spy).toHaveBeenCalledWith('p1', 'e1');
    expect(line).toHaveTextContent('Consumo: 1 mil tokens · US$ 3,50 estimados');
    expect(screen.queryByText(/estimativa parcial/)).not.toBeInTheDocument();
  });

  it('warns of a partial estimate when some runs have no cost', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
    vi.spyOn(api, 'getEpicUsage').mockResolvedValue(usage({ no_data_runs: 2 }));
    render('/projects/p1/epics/e1');
    expect(await screen.findByText(/estimativa parcial/)).toBeInTheDocument();
    expect(screen.getByLabelText('Consumo do épico')).toHaveTextContent('US$ 3,50');
  });

  it('shows zero tokens for an epic without consumption', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
    vi.spyOn(api, 'getEpicUsage').mockResolvedValue(
      usage({ cost_usd: 0, runs: 0, tokens: { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 } }),
    );
    render('/projects/p1/epics/e1');
    expect(await screen.findByLabelText('Consumo do épico')).toHaveTextContent('Consumo: 0 tokens · US$ 0,00');
  });

  it('does not break the page when the consumption fails to load', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ title: 'Auth' }));
    vi.spyOn(api, 'getEpicUsage').mockRejectedValue(new Error('boom'));
    render('/projects/p1/epics/e1');
    expect(await screen.findByRole('heading', { name: 'Auth' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Consumo do épico')).not.toBeInTheDocument();
  });

  it('shows the report of an archived epic', async () => {
    vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic({ archived_at: '2026-10-24T12:00:00Z', archived_by: 'ana', archive_reason: 'x' }));
    const report = vi.spyOn(api, 'getEpicReport').mockReturnValue(new Promise(() => {}));
    render('/projects/p1/epics/e1');
    const spy = vi.spyOn(api, 'getEpicUsage');
    await waitFor(() => expect(report).toHaveBeenCalledWith('p1', 'e1'));
    expect(spy).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Consumo do épico')).not.toBeInTheDocument();
  });
});
