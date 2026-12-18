import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeAppSettings, makeMe, makeProject } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { Navbar } from './Navbar';

function renderNavbar(route: string) {
  return renderWithProviders(<Navbar onCreateProject={() => {}} onViewAll={() => {}} />, { route });
}

describe('Navbar', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject()]);
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Minha Instância' }));
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it.each([
    ['in a project', '/projects/p1/board'],
    ['in the settings area', '/settings/globals'],
    ['at the root', '/'],
  ])('has no shortcuts to account pages %s (the avatar menu leads there)', (_, route) => {
    renderNavbar(route);
    expect(screen.queryByRole('link', { name: 'Tokens de acesso' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Configurações globais' })).not.toBeInTheDocument();
  });

  it('groups the selector and "Novo projeto" in the center, in order', async () => {
    renderNavbar('/projects/p1/board');
    const center = screen.getByTestId('navbar-center');
    const selector = within(center).getByRole('button', { name: /Projeto atual/ });
    const create = within(center).getByRole('button', { name: 'Novo projeto' });
    expect(selector).toHaveAttribute('aria-haspopup', 'menu');
    expect(selector.compareDocumentPosition(create) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('keeps the selector, runner status and notes link in the center without a project', () => {
    renderNavbar('/');
    const center = screen.getByTestId('navbar-center');
    expect(within(center).getByRole('button', { name: /Projeto atual/ })).toBeInTheDocument();
    // The runner status is the user's, not the project's (D12): it shows on every page.
    expect(within(center).getByTestId('runner-status')).toHaveAttribute('href', '/runner');
    expect(within(center).getByRole('link', { name: 'Notas' })).toHaveAttribute('href', '/notes');
  });

  it('hides "Novo projeto" on the home, where the page owns the primary action (FR-002)', () => {
    renderNavbar('/');
    expect(screen.queryByRole('button', { name: 'Novo projeto' })).not.toBeInTheDocument();
  });

  it('shows "Novo projeto" outside the home', () => {
    renderNavbar('/projects/p1/board');
    expect(screen.getByRole('button', { name: 'Novo projeto' })).toBeInTheDocument();
  });

  it('keeps the user menu on the right, outside the center', async () => {
    renderNavbar('/projects/p1/board');
    const end = screen.getByTestId('navbar-end');
    const center = screen.getByTestId('navbar-center');
    const userMenu = await within(end).findByRole('button', { name: /^Conta de / });
    expect(center).not.toContainElement(userMenu);
  });

  it('shows the instance name in the brand', async () => {
    renderNavbar('/');
    expect(await screen.findByText('Minha Instância')).toBeInTheDocument();
  });

  it('shows only the icon while the name loads', () => {
    vi.spyOn(api, 'getSettings').mockReturnValue(new Promise(() => {}));
    renderNavbar('/');
    const brand = screen.getAllByRole('link').find((link) => link.getAttribute('href') === '/');
    expect(brand).toBeDefined();
    expect(brand!.textContent?.trim()).toBe('');
  });
});
