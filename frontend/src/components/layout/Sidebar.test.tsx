import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useSidebarCollapsed } from '../../hooks/useSidebarCollapsed';
import { api } from '../../services/api';
import { readSidebarCollapsed, writeSidebarCollapsed } from '../../services/preferences';
import { makeMe, makeProject, renderWithProviders } from '../../test/utils';
import { ProjectSettingsSidebar, ProjectSidebar, SettingsSidebar } from './Sidebar';

function Harness() {
  const [collapsed, toggle] = useSidebarCollapsed();
  return <ProjectSidebar projectId="p1" collapsed={collapsed} onToggle={toggle} />;
}

const renderAt = (route: string) => renderWithProviders(<Harness />, { route, path: '/projects/:projectId/*' });

function mockNarrow(matches: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches, media: query }) as MediaQueryList);
}

describe('ProjectSidebar', () => {
  beforeEach(() => {
    localStorage.clear();
    mockNarrow(false);
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists the project sections and the runner page, and marks the current page', () => {
    renderAt('/projects/p1/epics/archive');
    const links = screen.getAllByRole('link');
    // Pipelines moved into the project properties (feature 026).
    expect(links.map((l) => l.textContent)).toEqual(['Kanban', 'Discover', 'Épicos', 'Runner', 'Propriedades']);
    expect(screen.getByRole('link', { name: 'Épicos' })).toHaveAttribute('aria-current', 'page');
  });

  it('links the runner item to the app-level runner page, not to a project page', async () => {
    renderAt('/projects/p1/board');
    const runner = screen.getByRole('link', { name: 'Runner' });
    expect(runner).toHaveAttribute('href', '/runner');
    await userEvent.click(runner);
    expect(screen.getByTestId('location')).toHaveTextContent('/runner');
  });

  it('marks the runner item on the runner page', () => {
    renderWithProviders(<Harness />, { route: '/runner', path: '/runner' });
    expect(screen.getByRole('link', { name: 'Runner' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Kanban' })).not.toHaveAttribute('aria-current');
  });

  it('ends with the project properties page, marked when open and named by its tooltip when collapsed', async () => {
    renderAt('/projects/p1/settings');
    const settings = screen.getAllByRole('link').at(-1);
    expect(settings).toHaveAccessibleName('Propriedades');
    expect(settings).toHaveAttribute('href', '/projects/p1/settings');
    expect(settings).toHaveAttribute('aria-current', 'page');

    await userEvent.click(screen.getByRole('button', { name: 'Recolher menu' }));
    expect(screen.getByRole('link', { name: 'Propriedades' })).toHaveAttribute('title', 'Propriedades');
  });

  it('has no usage item: usage lives in the project properties', () => {
    renderAt('/projects/p1/board');
    expect(screen.queryByRole('link', { name: 'Consumo' })).not.toBeInTheDocument();
    for (const link of screen.getAllByRole('link')) expect(link.getAttribute('href')).not.toMatch(/^\/usage/);
  });

  it('marks nothing on the old project runner address', () => {
    renderAt('/projects/p1/runner');
    for (const link of screen.getAllByRole('link')) expect(link).not.toHaveAttribute('aria-current');
  });

  it('navigates to a section', async () => {
    renderAt('/projects/p1/board');
    await userEvent.click(screen.getByRole('link', { name: 'Épicos' }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/epics');
  });

  it('collapses to icons with native tooltips and remembers the choice', async () => {
    renderAt('/projects/p1/board');
    const toggle = screen.getByRole('button', { name: 'Recolher menu' });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(toggle);

    expect(screen.getByRole('button', { name: 'Expandir menu' })).toHaveAttribute('aria-expanded', 'false');
    const kanban = screen.getByRole('link', { name: 'Kanban' });
    expect(kanban).toHaveAttribute('title', 'Kanban');
    expect(kanban).toHaveTextContent('');
    expect(readSidebarCollapsed('anonymous')).toBe(true);
  });

  it('starts collapsed when that was the saved choice', () => {
    writeSidebarCollapsed('anonymous', true);
    renderAt('/projects/p1/board');
    expect(screen.getByRole('button', { name: 'Expandir menu' })).toBeInTheDocument();
  });

  it('starts collapsed on narrow screens without a saved choice', () => {
    mockNarrow(true);
    renderAt('/projects/p1/board');
    expect(screen.getByRole('button', { name: 'Expandir menu' })).toBeInTheDocument();
  });
});

function SettingsHarness() {
  const [collapsed, toggle] = useSidebarCollapsed();
  return <SettingsSidebar collapsed={collapsed} onToggle={toggle} />;
}

describe('SettingsSidebar', () => {
  const renderSettings = (route: string) => renderWithProviders(<SettingsHarness />, { route });

  beforeEach(() => {
    localStorage.clear();
    mockNarrow(false);
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: 'Alpha' })]);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists the settings pages for admins, in order, and marks the current one', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['users.manage'] }));
    renderSettings('/settings/tokens');
    expect(screen.getByRole('navigation', { name: 'Configurações' })).toBeInTheDocument();
    await screen.findByRole('link', { name: 'Usuários' });
    expect(screen.getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Voltar ao dashboard',
      'Configurações globais',
      'Modelos',
      'Tokens de acesso',
      'Usuários',
    ]);
    expect(screen.getByRole('link', { name: 'Tokens de acesso' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Tokens de acesso' })).toHaveAttribute('href', '/settings/tokens');
    expect(screen.getByRole('link', { name: 'Configurações globais' })).toHaveAttribute('href', '/settings/globals');
    expect(screen.getByRole('link', { name: 'Modelos' })).toHaveAttribute('href', '/settings/models');
    expect(screen.getByRole('link', { name: 'Usuários' })).toHaveAttribute('href', '/settings/users');
    expect(screen.getByRole('link', { name: 'Voltar ao dashboard' })).not.toHaveAttribute('aria-current');
  });

  it('leaves user management out for members', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderSettings('/settings/globals');
    await waitFor(() => expect(api.getMe).toHaveBeenCalled());
    expect(screen.getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Voltar ao dashboard',
      'Configurações globais',
      'Modelos',
      'Tokens de acesso',
    ]);
    expect(screen.getByRole('link', { name: 'Modelos' })).toHaveAttribute('href', '/settings/models');
    expect(screen.queryByRole('link', { name: 'Usuários' })).not.toBeInTheDocument();
  });

  it('shares the collapsed preference with the project sidebar', async () => {
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    renderSettings('/settings/globals');
    await userEvent.click(screen.getByRole('button', { name: 'Recolher menu' }));
    expect(screen.getByRole('link', { name: 'Tokens de acesso' })).toHaveAttribute('title', 'Tokens de acesso');
    expect(readSidebarCollapsed('anonymous')).toBe(true);
  });
});

describe('ProjectSettingsSidebar (feature 026)', () => {
  function PropertiesHarness() {
    const [collapsed, toggle] = useSidebarCollapsed();
    return <ProjectSettingsSidebar projectId="p1" collapsed={collapsed} onToggle={toggle} />;
  }
  const renderProperties = (route: string) =>
    renderWithProviders(<PropertiesHarness />, { route, path: '/projects/:projectId/*' });

  beforeEach(() => {
    localStorage.clear();
    mockNarrow(false);
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('starts with the way back, then Geral, Consumo, Agentes, Pipelines and Quadros Kanban', () => {
    renderProperties('/projects/p1/settings');
    const links = screen.getAllByRole('link');
    expect(links.map((l) => [l.textContent, l.getAttribute('href')])).toEqual([
      ['Voltar ao dashboard', '/projects/p1/board'],
      ['Geral', '/projects/p1/settings'],
      ['Consumo', '/projects/p1/settings/usage'],
      ['Agentes', '/projects/p1/settings/agents'],
      ['Pipelines', '/projects/p1/settings/pipelines'],
      ['Quadros Kanban', '/projects/p1/settings/boards'],
    ]);
    expect(screen.getByRole('navigation', { name: 'Propriedades' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Geral' })).toHaveAttribute('aria-current', 'page');
  });

  it('marks only the open page: Geral is not active on the pages below it', () => {
    renderProperties('/projects/p1/settings/boards/SPEC');
    expect(screen.getByRole('link', { name: 'Quadros Kanban' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Geral' })).not.toHaveAttribute('aria-current');
  });

  it('goes back to the dashboard', async () => {
    renderProperties('/projects/p1/settings/usage');
    await userEvent.click(screen.getByRole('link', { name: 'Voltar ao dashboard' }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/board');
  });
});

