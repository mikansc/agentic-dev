import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { renderWithProviders } from '../test/utils';
import { usePermissions } from './usePermissions';

function Probe() {
  const { can } = usePermissions();
  return (
    <span data-testid="can">
      {can('delivery.delete') ? 'delete' : '-'} {can('delivery.unarchive') ? 'unarchive' : '-'}
    </span>
  );
}

describe('usePermissions', () => {
  it('allows nothing while loading', () => {
    vi.spyOn(api, 'getMe').mockReturnValue(new Promise(() => {}));
    renderWithProviders(<Probe />);
    expect(screen.getByTestId('can')).toHaveTextContent('- -');
  });

  it('allows nothing when /me fails', async () => {
    const getMe = vi.spyOn(api, 'getMe').mockRejectedValue(new Error('boom'));
    renderWithProviders(<Probe />);
    await vi.waitFor(() => expect(getMe).toHaveBeenCalled());
    expect(screen.getByTestId('can')).toHaveTextContent('- -');
  });

  it('follows the permission list, not is_admin', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue({ username: 'ana', is_admin: true, permissions: ['delivery.unarchive'] });
    renderWithProviders(<Probe />);
    expect(await screen.findByText('- unarchive')).toBeInTheDocument();
  });
});
