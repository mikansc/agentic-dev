import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import type { Delivery, DeliveryReport } from '../../types/api';
import { DeliveriesView } from './DeliveriesView';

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

    renderWithProviders(<DeliveriesView projectId="p1" onOpenCard={() => {}} />);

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

    renderWithProviders(<DeliveriesView projectId="p1" onOpenCard={() => {}} />);
    await userEvent.click(screen.getByRole('tab', { name: 'Arquivo' }));

    expect(await screen.findByRole('heading', { name: 'Antiga' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Resumo de execuções' })).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /arquivar/i })).not.toBeInTheDocument();
    expect(getBoard).not.toHaveBeenCalled();
  });
});
