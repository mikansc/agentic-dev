import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import type { Delivery, Permission } from '../../types/api';
import { DeliveryActions } from './DeliveryActions';

const active = makeDelivery();
const archived = makeDelivery({ archived_at: '2026-10-24T12:00:00Z', archived_by: 'ana', archive_reason: 'Done' });

function withPermissions(permissions: Permission[]) {
  vi.spyOn(api, 'getMe').mockResolvedValue({ username: 'ana', is_admin: permissions.length > 0, permissions });
}

describe('DeliveryActions', () => {
  it('offers only archiving to users without permissions', async () => {
    withPermissions([]);
    const { unmount } = renderWithProviders(<DeliveryActions delivery={active} />);
    expect(await screen.findByRole('button', { name: /arquivar/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
    unmount();

    renderWithProviders(<DeliveryActions delivery={archived} />);
    await vi.waitFor(() => expect(api.getMe).toHaveBeenCalled());
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('offers delete on both and unarchive on archived deliveries to admins', async () => {
    withPermissions(['delivery.delete', 'delivery.unarchive']);
    const { unmount } = renderWithProviders(<DeliveryActions delivery={active} />);
    expect(await screen.findByRole('button', { name: /excluir/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /desarquivar/i })).not.toBeInTheDocument();
    unmount();

    renderWithProviders(<DeliveryActions delivery={archived} />);
    expect(await screen.findByRole('button', { name: /desarquivar/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /excluir/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^arquivar$/i })).not.toBeInTheDocument();
  });

  it('unarchives after confirmation and reports the delivery back', async () => {
    withPermissions(['delivery.unarchive']);
    const unarchive = vi.spyOn(api, 'unarchiveDelivery').mockResolvedValue({} as Delivery);
    const onUnarchived = vi.fn();
    renderWithProviders(<DeliveryActions delivery={archived} onUnarchived={onUnarchived} />);
    await userEvent.click(await screen.findByRole('button', { name: /desarquivar/i }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /desarquivar/i }));
    expect(unarchive).toHaveBeenCalledWith('p1', 'd1');
    expect(onUnarchived).toHaveBeenCalledWith('d1');
  });
});
