import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { makeAppSettings, makeProject, renderWithProviders } from '../../test/utils';
import { Navbar } from './Navbar';

function renderNavbar(route: string, withProject: boolean) {
  const status = withProject ? { project: makeProject(), connected: true } : null;
  return renderWithProviders(<Navbar status={status} onCreateProject={() => {}} onViewAll={() => {}} />, { route });
}

describe('Navbar', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject()]);
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
    vi.spyOn(api, 'getMe').mockResolvedValue({ username: 'alice', is_admin: false, permissions: [] });
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Minha Instância' }));
  });
  afterEach(() => vi.restoreAllMocks());

  it.each([
    ['with a project', '/projects/p1/board', true],
    ['without a project', '/', false],
  ])('links to the global settings %s', (_, route, withProject) => {
    renderNavbar(route, withProject);
    const link = screen.getByRole('link', { name: 'Configurações globais' });
    expect(link).toHaveAttribute('href', '/settings');
    expect(link).not.toHaveAttribute('aria-current');
  });

  it('marks the global settings link as current on /settings', () => {
    renderNavbar('/settings', false);
    expect(screen.getByRole('link', { name: 'Configurações globais' })).toHaveAttribute('aria-current', 'page');
  });

  it('links to the access tokens page', () => {
    renderNavbar('/', false);
    expect(screen.getByRole('link', { name: 'Tokens de acesso' })).toHaveAttribute('href', '/tokens');
  });

  it('marks the access tokens link as current on /tokens', () => {
    renderNavbar('/tokens', false);
    expect(screen.getByRole('link', { name: 'Tokens de acesso' })).toHaveAttribute('aria-current', 'page');
  });

  it('shows the instance name in the brand', async () => {
    renderNavbar('/', false);
    expect(await screen.findByText('Minha Instância')).toBeInTheDocument();
  });

  it('shows only the icon while the name loads', () => {
    vi.spyOn(api, 'getSettings').mockReturnValue(new Promise(() => {}));
    renderNavbar('/', false);
    const brand = screen.getAllByRole('link').find((link) => link.getAttribute('href') === '/');
    expect(brand).toBeDefined();
    expect(brand!.textContent?.trim()).toBe('');
  });
});
