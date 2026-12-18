import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { redirectTo } from '../../services/navigation';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeMe } from '../../test/factories';
import { UserMenu } from './UserMenu';

// The vmThreads pool exposes jsdom's unforgeable `window.location`, so it cannot be
// stubbed. Intercept the navigation seam instead; the real call is `location.assign`.
vi.mock('../../services/navigation', () => ({ redirectTo: vi.fn() }));

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('UserMenu', () => {
  afterEach(() => vi.restoreAllMocks());

  it('uses the shared menu trigger with only avatar chrome', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });

    const trigger = await screen.findByRole('button', { name: /Conta de/ });
    const styles = getComputedStyle(trigger);
    expect(styles.padding).toBe('0px');
    expect(styles.borderTopWidth).toBe('0px');
    expect(styles.backgroundImage).toBe('none');
  });

  it('shows who is signed in', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ github_login: 'octocat', name: 'Mona Lisa' }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await user.click(await screen.findByRole('button', { name: 'Conta de octocat' }));
    expect(screen.getByText('Mona Lisa')).toBeInTheDocument();
    expect(screen.getByText('@octocat')).toBeInTheDocument();
  });

  it.each([
    ['admins', ['users.manage' as const]],
    ['members', []],
  ])('links %s to the settings area, right before signing out', async (_, permissions) => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions }));
    renderWithProviders(<UserMenu />, { route: '/' });
    await user.click(await screen.findByRole('button', { name: /Conta de/ }));
    const items = screen.getAllByRole('menuitem');
    expect(items.map((item) => item.textContent?.trim())).toEqual(['Configurações', 'Ajuda', 'Sair']);
    expect(screen.getByRole('menuitem', { name: 'Configurações' })).toHaveAttribute('href', '/settings');
    expect(screen.queryByRole('menuitem', { name: /Usuários/ })).not.toBeInTheDocument();
  });

  it('navigates with ArrowUp, ArrowDown, Home and End, and closes with Escape and Tab', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });
    const trigger = await screen.findByRole('button', { name: /Conta de/ });
    await user.click(trigger);

    const settings = screen.getByRole('menuitem', { name: 'Configurações' });
    const help = screen.getByRole('menuitem', { name: 'Ajuda' });
    const signOut = screen.getByRole('menuitem', { name: 'Sair' });
    expect(settings).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(help).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(signOut).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(settings).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(signOut).toHaveFocus();
    await user.keyboard('{Home}');
    expect(settings).toHaveFocus();
    await user.keyboard('{End}');
    expect(signOut).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    await user.click(trigger);
    await user.keyboard('{Tab}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes the menu when opening the settings', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UserMenu />, { route: '/' });
    await user.click(await screen.findByRole('button', { name: /Conta de/ }));
    await user.click(screen.getByRole('menuitem', { name: 'Configurações' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/settings');
  });

  it('signs out and goes to /login', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    const logout = vi.spyOn(api, 'logout').mockResolvedValue(undefined);
    renderWithProviders(<UserMenu />, { route: '/' });
    await user.click(await screen.findByRole('button', { name: /Conta de/ }));
    await user.click(screen.getByRole('menuitem', { name: /Sair/ }));
    expect(logout).toHaveBeenCalled();
    expect(redirectTo).toHaveBeenCalledWith('/login');
  });
});
