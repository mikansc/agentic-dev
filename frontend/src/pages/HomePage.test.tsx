import { screen } from '@testing-library/react';
import { api } from '../services/api';
import { touchRecent } from '../services/preferences';
import { makeAppSettings, makeMe, makeOperationsSummary, makeProject, renderWithProviders } from '../test/utils';
import type { OperationsSummary, Project } from '../types/api';
import { HomePage } from './HomePage';

function mocks(projects: Project[] = [makeProject({ id: 'p1', name: 'Alpha' })], summary: OperationsSummary = makeOperationsSummary()) {
  vi.spyOn(api, 'listProjects').mockResolvedValue(projects);
  vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(summary);
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
}

describe('HomePage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it('shows the portfolio, the announced continue action and recent activity, without redirecting', async () => {
    touchRecent('alice', 'p1');
    mocks(
      [
        makeProject({ id: 'p1', name: 'Alpha' }),
        makeProject({ id: 'p2', name: 'Beta', repo_url: 'https://github.com/acme/beta' }),
      ],
      makeOperationsSummary({
        counts: { running: 1, queued: 0, failed: 0 },
        recent: [
          {
            id: 'a1',
            project_id: 'p1',
            project_name: 'Alpha',
            kind: 'card',
            state: 'running',
            title: 'Add login endpoint',
            updated_at: '2026-12-09T14:00:00Z',
          },
        ],
      }),
    );
    renderWithProviders(<HomePage />, { route: '/' });

    expect(await screen.findByRole('heading', { name: 'Início' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: /^Alpha/ })).toHaveAttribute('href', '/projects/p1/board');
    expect(screen.getByRole('link', { name: /^Beta/ })).toHaveAttribute('href', '/projects/p2/board');
    expect(await screen.findByRole('button', { name: /Continuar em Alpha/ })).toBeInTheDocument();
    expect(await screen.findByText('Add login endpoint')).toBeInTheDocument();
    // The home is a real surface: it never silently redirects away from "/".
    expect(screen.getByTestId('location').textContent).toBe('/');
  });

  it('shows an actionable activation state without projects', async () => {
    mocks([]);
    renderWithProviders(<HomePage />, { route: '/' });
    expect(await screen.findByText('Nenhum projeto ainda')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Criar o primeiro projeto/ })).toBeInTheDocument();
  });

  it('offers a retry when the projects fail to load', async () => {
    vi.spyOn(api, 'listProjects').mockRejectedValue(new Error('boom'));
    vi.spyOn(api, 'getOperationsSummary').mockResolvedValue(makeOperationsSummary());
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
    renderWithProviders(<HomePage />, { route: '/' });
    expect(await screen.findByRole('button', { name: 'Tentar novamente' })).toBeInTheDocument();
  });
});
