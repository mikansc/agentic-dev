import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { DeliveriesPage } from '../../pages/DeliveriesPage';
import { makeDelivery, renderWithProviders, withProject } from '../../test/utils';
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
});
