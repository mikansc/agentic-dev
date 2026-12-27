import { screen } from '@testing-library/react';
import { TEMPLATES_CREATE_LABEL } from '../routes/paths';
import { api } from '../services/api';
import { touchRecent } from '../services/preferences';
import { makeAppSettings, makeMe, makeOperationsSummary, makeProject , makeProjectRepository} from '../test/factories';
import { renderWithProviders } from '../test/utils';
import type { OperationsSummary, Project } from '../types/api';
import { HomePage } from './HomePage';

function mocks(
  projects: Project[] = [makeProject({ id: 'p1', name: 'Alpha' })],
  summary: OperationsSummary = makeOperationsSummary(),
) {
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

  it('is a lean launcher: portfolio, one primary action, per-project status, no duplicate telemetry', async () => {
    touchRecent('alice', 'p1');
    mocks(
      [
        makeProject({ id: 'p1', name: 'Alpha' }),
        makeProject({
          id: 'p2',
          name: 'Beta',
          repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/beta', repo_slug: 'acme/beta' })],
        }),
      ],
      makeOperationsSummary({
        counts: { running: 2, queued: 0, failed: 0 },
        projects: [
          { project_id: 'p1', running: 2, queued: 0, failed: 0 },
          { project_id: 'p2', running: 0, queued: 0, failed: 0 },
        ],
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
    // The instance telemetry lives in the shell, not repeated here (FR-001).
    expect(screen.queryByRole('status', { name: 'Estado operacional' })).not.toBeInTheDocument();
    // Exactly one primary action, links included: the template shortcut must not carry the primary variant (FR-002).
    const newProject = screen.getByRole('button', { name: /Novo projeto/ });
    const primaryBackground = getComputedStyle(newProject).backgroundColor;
    expect(primaryBackground).not.toBe('');
    const primaryActions = [...screen.getAllByRole('button'), ...screen.getAllByRole('link')].filter(
      (element) => getComputedStyle(element).backgroundColor === primaryBackground,
    );
    expect(primaryActions).toEqual([newProject]);
    // The template shortcut is secondary and leads to the dedicated page.
    const shortcut = screen.getByRole('link', { name: TEMPLATES_CREATE_LABEL });
    expect(shortcut).toHaveAttribute('href', '/templates');
    expect(getComputedStyle(shortcut).backgroundColor).not.toBe(primaryBackground);
    // Each project card shows its live status (FR-003).
    expect(await screen.findByText('2 em execução')).toBeInTheDocument();
    expect(screen.getByText('Sem atividade')).toBeInTheDocument();
    expect(await screen.findByText('Add login endpoint')).toBeInTheDocument();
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
