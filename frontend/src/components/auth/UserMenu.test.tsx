import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '../../services/api';
import { redirectTo } from '../../services/navigation';
import { makeMe, renderWithProviders } from '../../test/utils';
import { UserMenu } from './UserMenu';

// The vmThreads pool exposes jsdom's unforgeable `window.location`, so it cannot be
// stubbed. Intercept the navigation seam instead; the real call is `location.assign`.
vi.mock('../../services/navigation', () => ({ redirectTo: vi.fn() }));

describe('UserMenu', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows who is signed in', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ github_login: 'octocat', name: 'Mona Lisa' }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: 'Conta de octocat' }));
    expect(screen.getByText('Mona Lisa')).toBeInTheDocument();
    expect(screen.getByText('@octocat')).toBeInTheDocument();
  });

  it.each([
    ['admins', ['users.manage' as const]],
    ['members', []],
  ])('links %s to the settings area, right before signing out', async (_, permissions) => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    const items = screen.getAllByRole('menuitem');
    expect(items.map((item) => item.textContent?.trim())).toEqual(['Configurações', 'Ajuda', 'Sair']);
    expect(screen.getByRole('menuitem', { name: 'Configurações' })).toHaveAttribute('href', '/settings');
    expect(screen.queryByRole('menuitem', { name: /Usuários/ })).not.toBeInTheDocument();
  });

  it('navigates with ArrowUp, ArrowDown, Home and End, and closes with Escape and Tab', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });
    const trigger = await screen.findByRole('button', { name: /Conta de/ });
    await userEvent.click(trigger);

    const settings = screen.getByRole('menuitem', { name: 'Configurações' });
    const help = screen.getByRole('menuitem', { name: 'Ajuda' });
    const signOut = screen.getByRole('menuitem', { name: 'Sair' });
    expect(settings).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(help).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(signOut).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(settings).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    expect(signOut).toHaveFocus();
    await userEvent.keyboard('{Home}');
    expect(settings).toHaveFocus();
    await userEvent.keyboard('{End}');
    expect(signOut).toHaveFocus();

    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    await userEvent.click(trigger);
    await userEvent.keyboard('{Tab}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes the menu when opening the settings', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Configurações' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/settings');
  });

  it('signs out and goes to /login', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    const logout = vi.spyOn(api, 'logout').mockResolvedValue(undefined);
    renderWithProviders(<UserMenu />, { route: '/' });
    await userEvent.click(await screen.findByRole('button', { name: /Conta de/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: /Sair/ }));
    expect(logout).toHaveBeenCalled();
    expect(redirectTo).toHaveBeenCalledWith('/login');
  });
});
