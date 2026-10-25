import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useSidebarCollapsed } from '../../hooks/useSidebarCollapsed';
import { api } from '../../services/api';
import { readSidebarCollapsed, writeSidebarCollapsed } from '../../services/preferences';
import { renderWithProviders } from '../../test/utils';
import { Sidebar } from './Sidebar';

function Harness() {
  const [collapsed, toggle] = useSidebarCollapsed();
  return <Sidebar projectId="p1" collapsed={collapsed} onToggle={toggle} />;
}

const renderAt = (route: string) => renderWithProviders(<Harness />, { route, path: '/projects/:projectId/*' });

function mockNarrow(matches: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches, media: query }) as MediaQueryList);
}

describe('Sidebar', () => {
  beforeEach(() => {
    localStorage.clear();
    mockNarrow(false);
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists the project sections without the runner and marks the current page', () => {
    renderAt('/projects/p1/deliveries/archive');
    const links = screen.getAllByRole('link');
    expect(links.map((l) => l.textContent)).toEqual(['Kanban', 'Entregas', 'Pipelines', 'Agentes', 'Configurações']);
    expect(screen.getByRole('link', { name: 'Entregas' })).toHaveAttribute('aria-current', 'page');
  });

  it('ends with the settings page, marked when open and named by its tooltip when collapsed', async () => {
    renderAt('/projects/p1/settings');
    const settings = screen.getAllByRole('link').at(-1);
    expect(settings).toHaveAccessibleName('Configurações');
    expect(settings).toHaveAttribute('href', '/projects/p1/settings');
    expect(settings).toHaveAttribute('aria-current', 'page');

    await userEvent.click(screen.getByRole('button', { name: 'Recolher menu' }));
    expect(screen.getByRole('link', { name: 'Configurações' })).toHaveAttribute('title', 'Configurações');
  });

  it('marks nothing on the runner page', () => {
    renderAt('/projects/p1/runner');
    for (const link of screen.getAllByRole('link')) expect(link).not.toHaveAttribute('aria-current');
  });

  it('navigates to a section', async () => {
    renderAt('/projects/p1/board');
    await userEvent.click(screen.getByRole('link', { name: 'Pipelines' }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/pipelines');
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
