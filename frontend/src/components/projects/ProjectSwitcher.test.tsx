import { screen, waitFor, within } from '@testing-library/react';
import { api } from '../../services/api';
import { readRecent, touchRecent } from '../../services/preferences';
import { makeProject, makeProjectRepository } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ProjectSwitcher } from './ProjectSwitcher';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const projects = Array.from({ length: 7 }, (_, i) =>
  makeProject({ id: `p${i + 1}`, name: i === 0 ? 'Projeto com um nome muito longo que não cabe no seletor' : `Projeto ${i + 1}` }),
);

function renderSwitcher(onViewAll = vi.fn()) {
  renderWithProviders(<ProjectSwitcher onViewAll={onViewAll} />, {
    route: '/projects/p1/epics/archive',
    path: '/projects/:projectId/*',
  });
  return onViewAll;
}

const location = () => screen.getByTestId('location').textContent;

describe('ProjectSwitcher', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    vi.spyOn(api, 'listProjects').mockResolvedValue(projects);
  });
  afterEach(() => vi.restoreAllMocks());

  const recentOrder = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6'];
  const touchAll = (ids: string[]) => ids.forEach((id) => touchRecent('anonymous', id));

  it('shows the current project and the five most recent ones, newest first, then "Visualizar todos"', async () => {
    touchAll(recentOrder);
    renderSwitcher();
    const trigger = await screen.findByRole('button', { name: /Projeto atual: Projeto com um nome muito longo/ });
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    expect(trigger).toHaveAttribute('title', projects[0]!.name);

    await user.click(trigger);
    const items = within(screen.getByRole('menu', { name: 'Projetos recentes' })).getAllByRole('menuitem');
    expect(items.map((i) => i.textContent?.trim())).toEqual(['Projeto 6', 'Projeto 5', 'Projeto 4', 'Projeto 3', 'Projeto 2', 'Visualizar todos']);
  });

  it('keeps the full name of a 100+ character project in the text and the title (the cut is CSS only)', async () => {
    const longName = 'Projeto '.repeat(15).trim();
    expect(longName.length).toBeGreaterThan(100);
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: longName })]);
    touchRecent('anonymous', 'p1');
    renderSwitcher();
    const trigger = await screen.findByRole('button', { name: `Projeto atual: ${longName}` });
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    expect(trigger).toHaveAttribute('title', longName);
    expect(trigger).toHaveTextContent(longName);
  });

  it('uses the shared navbar trigger at the fixed selector width and the 280px menu', async () => {
    renderSwitcher();
    const trigger = await screen.findByRole('button', { name: /Projeto atual/ });
    expect(getComputedStyle(trigger).width).toBe('180px');
    expect(getComputedStyle(trigger).minHeight).toBe('0px');

    await user.click(trigger);
    expect(getComputedStyle(screen.getByRole('menu', { name: 'Projetos recentes' })).width).toBe('280px');
  });

  it('switches project keeping the section and tab', async () => {
    touchAll(recentOrder);
    renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    await user.click(screen.getByRole('menuitem', { name: 'Projeto 4' }));
    expect(location()).toBe('/projects/p4/epics/archive');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on Escape, returning focus, without navigating', async () => {
    touchAll(recentOrder);
    renderSwitcher();
    const trigger = await screen.findByRole('button', { name: /Projeto atual/ });
    await user.click(trigger);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(location()).toBe('/projects/p1/epics/archive');
  });

  it('closes on a click outside', async () => {
    renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    await user.click(document.body);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('moves focus with the arrow keys', async () => {
    touchAll(['p3', 'p2']);
    renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    expect(screen.getByRole('menuitem', { name: 'Projeto 2' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Projeto 3' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Visualizar todos' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Projeto 2' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Visualizar todos' })).toHaveFocus();
  });

  it('shows the repository count badge in Portuguese for multi-repository projects', async () => {
    const multi = makeProject({
      id: 'p2',
      name: 'Multi',
      repositories: [
        makeProjectRepository({ id: 'r1', label: 'api' }),
        makeProjectRepository({ id: 'r2', label: 'web' }),
      ],
    });
    vi.spyOn(api, 'listProjects').mockResolvedValue([projects[0]!, multi]);
    touchAll(['p1', 'p2']);
    renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    expect(within(screen.getByRole('menuitem', { name: /Multi/ })).getByText('2 repositórios')).toBeInTheDocument();
  });

  it('lists only the projects accessed so far', async () => {
    touchAll(['p3', 'p2']);
    renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    expect(screen.getAllByRole('menuitem')).toHaveLength(3);
  });

  it('opens the full list from "Visualizar todos"', async () => {
    const onViewAll = renderSwitcher();
    await user.click(await screen.findByRole('button', { name: /Projeto atual/ }));
    await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
    await waitFor(() => expect(onViewAll).toHaveBeenCalled());
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('moves the focus to the trigger before opening the full list, so the modal can return it there', async () => {
    let focused: Element | null = null;
    renderSwitcher(vi.fn(() => (focused = document.activeElement)));
    const trigger = await screen.findByRole('button', { name: /Projeto atual/ });
    await user.click(trigger);
    await user.click(screen.getByRole('menuitem', { name: 'Visualizar todos' }));
    expect(focused).toBe(trigger);
  });

  describe('in the settings area', () => {
    const renderInSettings = () => renderWithProviders(<ProjectSwitcher onViewAll={vi.fn()} />, { route: '/settings/tokens' });

    it('shows the most recent project as the current one', async () => {
      touchAll(['p2', 'p3']);
      renderInSettings();
      const trigger = await screen.findByRole('button', { name: 'Projeto atual: Projeto 3' });
      await user.click(trigger);
      expect(screen.getByRole('menuitem', { name: 'Projeto 3' })).toHaveAttribute('aria-current', 'true');
      expect(screen.getByRole('menuitem', { name: 'Projeto 2' })).not.toHaveAttribute('aria-current');
    });

    it('shows no project without recents, even with projects registered', async () => {
      renderInSettings();
      await waitFor(() => expect(api.listProjects).toHaveBeenCalled());
      expect(await screen.findByRole('button', { name: 'Projeto atual: Nenhum projeto' })).toBeInTheDocument();
    });

    it('skips recents of projects that no longer exist', async () => {
      touchAll(['p2', 'gone']);
      renderInSettings();
      expect(await screen.findByRole('button', { name: 'Projeto atual: Projeto 2' })).toBeInTheDocument();
    });

    it('switches the selected project without leaving the settings', async () => {
      touchAll(['p2', 'p3']);
      renderInSettings();
      await user.click(await screen.findByRole('button', { name: 'Projeto atual: Projeto 3' }));
      await user.click(screen.getByRole('menuitem', { name: 'Projeto 2' }));
      expect(location()).toBe('/settings/tokens');
      expect(readRecent('anonymous')[0]).toBe('p2');
      expect(await screen.findByRole('button', { name: 'Projeto atual: Projeto 2' })).toBeInTheDocument();
      expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    });
  });
});
