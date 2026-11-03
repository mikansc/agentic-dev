import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary, makeMe, renderWithProviders } from '../../test/utils';
import type { Permission } from '../../types/api';
import { EpicActions } from './EpicActions';

const active = makeEpicSummary();
const archived = makeEpicSummary({ archived_at: '2026-10-24T12:00:00Z', archived_by: 'ana', archive_reason: 'Done' });

function withPermissions(permissions: Permission[]) {
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ username: 'ana', permissions }));
}

describe('EpicActions', () => {
  it('offers only archiving to users without permissions', async () => {
    withPermissions([]);
    const { unmount } = renderWithProviders(<EpicActions epic={active} />);
    expect(await screen.findByRole('button', { name: /arquivar/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
    unmount();

    renderWithProviders(<EpicActions epic={archived} />);
    await vi.waitFor(() => expect(api.getMe).toHaveBeenCalled());
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('offers delete but never unarchive to admins', async () => {
    withPermissions(['epic.delete']);
    const { unmount } = renderWithProviders(<EpicActions epic={active} />);
    expect(await screen.findByRole('button', { name: /excluir/i })).toBeInTheDocument();
    unmount();

    renderWithProviders(<EpicActions epic={archived} />);
    expect(await screen.findByRole('button', { name: /excluir/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /desarquivar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^arquivar$/i })).not.toBeInTheDocument();
  });
});
