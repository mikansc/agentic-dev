import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Epic } from '../../types/api';
import { ARCHIVE_IN_REVIEW_TEXT } from './EpicActions';
import { EpicRowActions } from './EpicRowActions';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => vi.restoreAllMocks());

const epic = makeEpicSummary({ id: 'e1', title: 'Auth' });

async function openMenu() {
  await user.click(screen.getByRole('button', { name: 'Mais ações de Auth' }));
  return screen.getByRole('menu', { name: 'Ações de Auth' });
}

describe('EpicRowActions', () => {
  it('opens the archive dialog from the row menu', async () => {
    renderWithProviders(<EpicRowActions epic={epic} />);
    expect(await openMenu()).toHaveAttribute('role', 'menu');
    await user.click(screen.getByRole('menuitem', { name: /arquivar/i }));
    expect(screen.getByRole('dialog', { name: 'Arquivar "Auth"' })).toBeInTheDocument();
  });

  it('archives through the same flow as the epic detail', async () => {
    const archive = vi.spyOn(api, 'archiveEpic').mockResolvedValue({} as Epic);
    renderWithProviders(<EpicRowActions epic={epic} />);
    await openMenu();
    await user.click(screen.getByRole('menuitem', { name: /arquivar/i }));
    await user.type(screen.getByLabelText(/motivo/i), 'Substituído pela SSO');
    await user.click(screen.getByRole('button', { name: /^arquivar$/i }));

    expect(archive).toHaveBeenCalledWith('p1', 'e1', 'Substituído pela SSO');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('disables archiving while the product is in review', async () => {
    renderWithProviders(<EpicRowActions epic={{ ...epic, product_in_review: true }} />);
    await openMenu();
    const archive = screen.getByRole('menuitem', { name: /arquivar/i });
    expect(archive).toBeDisabled();
    expect(archive).toHaveAttribute('title', ARCHIVE_IN_REVIEW_TEXT);
  });

  it('closes the menu when dismissing it', async () => {
    renderWithProviders(<EpicRowActions epic={epic} />);
    await openMenu();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });
});
