import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpic, makeEpicSummary, renderWithProviders, setupUser } from '../../test/utils';
import { EpicsView } from './EpicsView';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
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
    expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/epics/e9');
  });

  it('lists the archived epics with who archived them and why', async () => {
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([
      makeEpicSummary({ archived_at: '2026-10-24T12:00:00Z', archived_by: 'ana', archive_reason: 'Feito' }),
    ]);
    renderWithProviders(<EpicsView projectId="p1" tab="archive" />, ROUTE);
    const table = await screen.findByRole('table', { name: 'Épicos arquivados' });
    expect(within(table).getAllByText('Arquivado').length).toBeGreaterThan(0);
    expect(within(table).getByText('Feito')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /novo épico/i })).not.toBeInTheDocument();
  });
});
