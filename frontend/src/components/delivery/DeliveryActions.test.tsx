import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import type { Permission } from '../../types/api';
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

  it('offers delete but never unarchive to admins', async () => {
    withPermissions(['delivery.delete']);
    const { unmount } = renderWithProviders(<DeliveryActions delivery={active} />);
    expect(await screen.findByRole('button', { name: /excluir/i })).toBeInTheDocument();
    unmount();

    renderWithProviders(<DeliveryActions delivery={archived} />);
    expect(await screen.findByRole('button', { name: /excluir/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /desarquivar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^arquivar$/i })).not.toBeInTheDocument();
  });
});
