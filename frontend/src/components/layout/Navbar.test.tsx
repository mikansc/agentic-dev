import { screen, within } from '@testing-library/react';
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

  it('groups the selector, "Novo projeto" and the runner status in the center, in order', async () => {
    renderNavbar('/projects/p1/board', true);
    const center = screen.getByTestId('navbar-center');
    const selector = within(center).getByRole('button', { name: /Projeto atual/ });
    const create = within(center).getByRole('button', { name: 'Novo projeto' });
    const runner = within(center).getByTestId('runner-status');
    expect(selector).toHaveAttribute('aria-haspopup', 'menu');
    expect(selector.compareDocumentPosition(create) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(create.compareDocumentPosition(runner) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('keeps only the selector and "Novo projeto" in the center without a project', () => {
    renderNavbar('/', false);
    const center = screen.getByTestId('navbar-center');
    expect(within(center).getByRole('button', { name: /Projeto atual/ })).toBeInTheDocument();
    expect(within(center).getByRole('button', { name: 'Novo projeto' })).toBeInTheDocument();
    expect(screen.queryByTestId('runner-status')).not.toBeInTheDocument();
  });

  it('puts the connection pill and the user menu on the right, outside the center', async () => {
    renderNavbar('/projects/p1/board', true);
    const end = screen.getByTestId('navbar-end');
    const center = screen.getByTestId('navbar-center');
    const pill = within(end).getByTitle('Conexão em tempo real com o backend');
    const userMenu = await within(end).findByRole('button', { name: /^Conta de / });
    expect(center).not.toContainElement(pill);
    expect(center).not.toContainElement(userMenu);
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
