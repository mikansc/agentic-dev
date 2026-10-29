import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { DeliveriesPage } from '../../pages/DeliveriesPage';
import { makeDelivery, makePhaseConfig, renderWithProviders, withProject } from '../../test/utils';
import type { Delivery, DeliveryReport } from '../../types/api';

function renderPage(route = '/projects/p1/deliveries') {
  return renderWithProviders(withProject(<DeliveriesPage />), { route, path: '/projects/:projectId/deliveries/:tab?' });
}

const active = makeDelivery({ id: 'a1', title: 'Ativa' });
const archived = makeDelivery({
  id: 'x1',
  title: 'Antiga',
  archived_at: '2026-10-24T12:00:00Z',
  archived_by: 'michael',
  archive_reason: 'Substituída pela SSO',
});

describe('DeliveriesView', () => {
  it('shows the project phases from the server, in their configured order', async () => {
    const config = makePhaseConfig();
    config.phases.splice(1, 0, { key: 'p_sec', name: 'Revisão de Segurança', description: null, position: 1, fixed: false, agent_count: 0 });
    vi.spyOn(api, 'getPhases').mockResolvedValue(config);
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([{ ...active, phase: 'p_sec', phase_name: 'Revisão de Segurança' }]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([]);
    vi.spyOn(api, 'getDelivery').mockResolvedValue({ ...active, phase: 'p_sec', stages: [], cards: [] } as Delivery);

    renderPage();

    const steps = await screen.findByRole('list', { name: 'Fases da entrega' });
    expect(await within(steps).findByText('2. Revisão de Segurança')).toBeInTheDocument();
    expect(within(steps).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      '1. Discovery',
      '2. Revisão de Segurança',
      '3. Estudos Técnicos',
      '4. Decisões Técnicas',
      '5. Lista de Tarefas',
      '6. Execução',
    ]);
    expect(within(steps).getByText('2. Revisão de Segurança').closest('li')).toHaveAttribute('aria-current', 'step');
    const list = screen.getByRole('list', { name: 'Entregas ativas' });
    expect(within(list).getByText('Revisão de Segurança')).toBeInTheDocument();
  });

  it('lists active and archived deliveries in separate tabs', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([active]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([archived]);
    vi.spyOn(api, 'getDelivery').mockResolvedValue({ ...active, stages: [], cards: [] } as Delivery);

    renderPage();

    const activeList = await screen.findByRole('list', { name: 'Entregas ativas' });
    expect(await within(activeList).findByText('Ativa')).toBeInTheDocument();
    expect(within(activeList).queryByText('Antiga')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('tab', { name: 'Arquivo' }));
    const archivedList = screen.getByRole('list', { name: 'Entregas arquivadas' });
    expect(within(archivedList).getByText('Antiga')).toBeInTheDocument();
    expect(within(archivedList).getAllByText('Substituída pela SSO').length).toBeGreaterThan(0);
  });

  it('opens an archived delivery as its report, without the board or the stage editor', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([archived]);
    vi.spyOn(api, 'getDeliveryReport').mockResolvedValue({
      delivery: archived,
      project: { id: 'p1', name: 'Demo' },
      archive: null,
      archive_history: [],
      stages: [],
      run_summary: [],
      cards: [],
    } satisfies DeliveryReport);
    const getBoard = vi.spyOn(api, 'getBoard');

    renderPage();
    await userEvent.click(screen.getByRole('tab', { name: 'Arquivo' }));

    expect(await screen.findByRole('heading', { name: 'Antiga' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Resumo de execuções' })).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /arquivar/i })).not.toBeInTheDocument();
    expect(getBoard).not.toHaveBeenCalled();
  });

  it('keeps the selected tab in the address', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([active]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([archived]);
    vi.spyOn(api, 'getDelivery').mockResolvedValue({ ...active, stages: [], cards: [] } as Delivery);
    vi.spyOn(api, 'getDeliveryReport').mockReturnValue(new Promise(() => {}));

    renderPage();
    expect(screen.getByRole('tab', { name: 'Ativas' })).toHaveAttribute('aria-selected', 'true');
    await userEvent.click(screen.getByRole('tab', { name: 'Arquivo' }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/deliveries/archive');
    expect(screen.getByRole('tab', { name: 'Arquivo' })).toHaveAttribute('aria-selected', 'true');
  });

  it('opens the archive tab from its address', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([active]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([archived]);
    vi.spyOn(api, 'getDeliveryReport').mockReturnValue(new Promise(() => {}));

    renderPage('/projects/p1/deliveries/archive');
    expect(await screen.findByRole('list', { name: 'Entregas arquivadas' })).toBeInTheDocument();
  });

  it('falls back to the active tab for an unknown tab', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([]);

    renderPage('/projects/p1/deliveries/xyz');
    expect(await screen.findByRole('list', { name: 'Entregas ativas' })).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/projects\/p1\/deliveries$/);
  });

  it('opens the delivery named in ?delivery= and links back to its Discover conversation', async () => {
    const other = makeDelivery({ id: 'a2', title: 'Da ideia' });
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([active, other]);
    vi.spyOn(api, 'listArchivedDeliveries').mockResolvedValue([]);
    const get = vi
      .spyOn(api, 'getDelivery')
      .mockImplementation(async (_p, id) =>
        ({ ...(id === 'a2' ? other : active), stages: [], cards: [], source_idea_id: id === 'a2' ? 'i5' : null }) as Delivery,
      );

    renderPage('/projects/p1/deliveries?delivery=a2');

    const link = await screen.findByRole('link', { name: /ver conversa de origem/i });
    expect(link).toHaveAttribute('href', '/projects/p1/discover/i5');
    expect(get).toHaveBeenCalledWith('p1', 'a2');
  });
});

