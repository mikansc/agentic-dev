import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary, makeMe } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import type { Permission } from '../../types/api';
import { ARCHIVE_IN_REVIEW_TEXT, EpicActions } from './EpicActions';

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

describe('EpicActions with the product in review (recomeçar conversas, D6)', () => {
  it('disables archiving and explains why', async () => {
    withPermissions([]);
    renderWithProviders(<EpicActions epic={{ ...active, product_in_review: true }} />);
    const archive = await screen.findByRole('button', { name: /arquivar/i });
    expect(archive).toBeDisabled();
    expect(archive).toHaveAttribute('title', ARCHIVE_IN_REVIEW_TEXT);
  });
});
