import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '../../services/api';
import { makeMe, renderWithProviders } from '../../test/utils';
import { UserMenu } from './UserMenu';

describe('UserMenu', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows who is signed in', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ github_login: 'octocat', name: 'Mona Lisa' }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: 'Conta de octocat' }));
    expect(screen.getByText('Mona Lisa')).toBeInTheDocument();
    expect(screen.getByText('@octocat')).toBeInTheDocument();
  });

  it('links admins to user management', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['users.manage'] }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    expect(screen.getByRole('menuitem', { name: /Usuários/ })).toHaveAttribute('href', '/settings/users');
  });

  it('hides user management from members', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    expect(screen.queryByRole('menuitem', { name: /Usuários/ })).not.toBeInTheDocument();
  });

  it('signs out and goes to /login', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    const logout = vi.spyOn(api, 'logout').mockResolvedValue(undefined);
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: /Sair/ }));
    expect(logout).toHaveBeenCalled();
    expect(assign).toHaveBeenCalledWith('/login');
    vi.unstubAllGlobals();
  });
});
