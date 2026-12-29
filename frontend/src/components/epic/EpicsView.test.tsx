import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeBoard, makeEpic, makeEpicSummary } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Epic } from '../../types/api';
import { EpicsView } from './EpicsView';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  // Without boards the creation form sends no board_id; the test that picks a board mocks its own list.
  vi.spyOn(api, 'listBoards').mockResolvedValue([]);
});

const ROUTE = { route: '/projects/p1/epics', path: '/projects/:projectId/epics' };

afterEach(() => vi.restoreAllMocks());

describe('EpicsView', () => {
  it('lists the active epics with their state and progress, linking to each epic', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([
      makeEpicSummary({ id: 'e1', title: 'Auth', status: 'executing', cards_total: 4, cards_done: 1 }),
      makeEpicSummary({ id: 'e2', title: 'Billing' }),
    ]);
    renderWithProviders(<EpicsView projectId="p1" tab="active" />, ROUTE);

    const table = await screen.findByRole('table', { name: 'Épicos ativos' });
    const auth = within(table).getByRole('link', { name: 'Auth' });
    expect(auth).toHaveAttribute('href', '/projects/p1/epics/e1');
    expect(within(table).getByText('Em execução')).toBeInTheDocument();
    expect(within(table).getByLabelText('1 de 4 cards concluídos')).toBeInTheDocument();
    expect(within(table).getByText('Sem cards')).toBeInTheDocument();
  });

  it('creates an epic from a PRD and opens it', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createEpic').mockResolvedValue(makeEpic({ id: 'e9' }));
    renderWithProviders(<EpicsView projectId="p1" tab="active" />, ROUTE);

    await user.click(await screen.findByRole('button', { name: /novo épico/i }));
    await user.type(screen.getByLabelText('Título do épico'), 'Exportar PDF');
    await user.type(screen.getByLabelText('PRD (Markdown)'), '# PRD');
    await user.click(screen.getByRole('button', { name: /criar épico/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Exportar PDF', objective: '', prd: '# PRD' });
    await vi.waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/epics/e9'));
  });

  it('preselects the default board and sends the chosen board_id when creating an epic', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    const create = vi.spyOn(api, 'createEpic').mockResolvedValue(makeEpic({ id: 'e9' }));
    renderWithProviders(<EpicsView projectId="p1" tab="active" />, ROUTE);

    await user.click(await screen.findByRole('button', { name: /novo épico/i }));
    const select = await screen.findByLabelText('Quadro dos cards');
    await vi.waitFor(() => expect(select).toHaveValue('b1'));
    await user.selectOptions(select, 'b2');
    await user.type(screen.getByLabelText('Título do épico'), 'Exportar PDF');
    await user.click(screen.getByRole('button', { name: /criar épico/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Exportar PDF',
      objective: '',
      prd: '',
      board_id: 'b2',
    });
  });

  it('archives an active epic from the row menu', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'e1', title: 'Auth' })]);
    const archive = vi.spyOn(api, 'archiveEpic').mockResolvedValue({} as Epic);
    renderWithProviders(<EpicsView projectId="p1" tab="active" />, ROUTE);

    const table = await screen.findByRole('table', { name: 'Épicos ativos' });
    await user.click(within(table).getByRole('button', { name: 'Mais ações de Auth' }));
    await user.click(screen.getByRole('menuitem', { name: /arquivar/i }));
    await user.type(screen.getByLabelText(/motivo/i), 'Duplicado');
    await user.click(screen.getByRole('button', { name: /^arquivar$/i }));

    expect(archive).toHaveBeenCalledWith('p1', 'e1', 'Duplicado');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('disables archiving in the list while the product is in review', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([
      makeEpicSummary({ id: 'e1', title: 'Auth', product_in_review: true }),
    ]);
    renderWithProviders(<EpicsView projectId="p1" tab="active" />, ROUTE);

    const table = await screen.findByRole('table', { name: 'Épicos ativos' });
    await user.click(within(table).getByRole('button', { name: 'Mais ações de Auth' }));
    expect(screen.getByRole('menuitem', { name: /arquivar/i })).toBeDisabled();
  });

  it('lists the archived epics with who archived them and why', async () => {
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([
      makeEpicSummary({ archived_at: '2026-10-24T12:00:00Z', archived_by: 'ana', archive_reason: 'Feito' }),
    ]);
    renderWithProviders(<EpicsView projectId="p1" tab="archive" />, ROUTE);
    const table = await screen.findByRole('table', { name: 'Épicos arquivados' });
    expect(within(table).getAllByText('Arquivado').length).toBeGreaterThan(0);
    expect(within(table).getByText('Feito')).toBeInTheDocument();
    expect(within(table).queryByRole('button', { name: /mais ações/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /novo épico/i })).not.toBeInTheDocument();
  });
});
