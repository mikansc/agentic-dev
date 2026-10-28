import { screen } from '@testing-library/react';
import { api } from '../../services/api';
import { makeAppSettings, makeMe, makeProject, renderWithProviders } from '../../test/utils';
import { Navbar } from './Navbar';

function renderNavbar(route: string, withProject: boolean) {
  const status = withProject ? { project: makeProject(), connected: true } : null;
  return renderWithProviders(<Navbar status={status} onCreateProject={() => {}} onViewAll={() => {}} />, { route });
}

describe('Navbar', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject()]);
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Minha Instância' }));
  });
  afterEach(() => vi.restoreAllMocks());

  it.each([
    ['in a project', '/projects/p1/board', true],
    ['in the settings area', '/settings/globals', false],
    ['at the root', '/', false],
  ])('has no shortcuts to account pages %s (the avatar menu leads there)', (_, route, withProject) => {
    renderNavbar(route, withProject);
    expect(screen.queryByRole('link', { name: 'Tokens de acesso' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Configurações globais' })).not.toBeInTheDocument();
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
